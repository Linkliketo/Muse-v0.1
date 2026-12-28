"""Pass preview/redeem, admin batch generation and listings (PRD Ch8)."""

from __future__ import annotations

import copy
import logging
from datetime import datetime, timedelta

import redis.asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.rate_limit import enforce_rate_limit
from app.core.time import as_utc, utcnow
from app.core.validation import (
    validate_allowed_targets,
    validate_entitlement_status,
    validate_pass_duration_hours,
    validate_pass_scope_type,
    validate_pass_status,
    validate_pass_ticket_type,
    validate_quota_config,
)
from app.models.entities import (
    Entitlement,
    ModelSeries,
    ModelVersion,
    Pass,
    PassBatch,
    PassRedemption,
    User,
)
from app.schemas.passes import (
    AdminPassGenerationOut,
    PassApplicableModelOut,
    PassBatchCreateRequest,
    PassBatchListOut,
    PassBatchOut,
    PassCreatedOut,
    PassListItemOut,
    PassListOut,
    PassPreviewOut,
    RedeemResultOut,
)
from app.services.audit_service import write_audit_log
from app.services.crypto_service import encrypt_pass_plain
from app.services.entitlement_service import build_entitlement_summary, compute_entitlement_status
from app.services.pass_codes import (
    generate_pass_plain,
    hash_pass_plain,
    mask_pass_plain,
    normalize_pass_plain,
)

logger = logging.getLogger(__name__)

PORTAL_VISIBLE_STATUSES = ("canary", "trial", "released", "maintenance", "archived")
DEFAULT_SWELL_QUOTA = {"daily_turns": 20, "daily_video_seconds": 120}


def _fail_key(user_id: str) -> str:
    return f"pass:fail:{user_id}"


def _lock_key(user_id: str) -> str:
    return f"pass:lock:{user_id}"


async def _ensure_not_locked(settings: Settings, redis_cache: aioredis.Redis, user_id: str) -> None:
    if not settings.rate_limit_enabled:
        return
    try:
        ttl = await redis_cache.ttl(_lock_key(user_id))
    except Exception as exc:  # noqa: BLE001 - fail open if Redis-C is down
        logger.warning("pass lock check skipped (redis error: %s)", type(exc).__name__)
        return
    if isinstance(ttl, int) and ttl > 0:
        raise AppError(
            429,
            ErrorCode.AUTH_RATE_LIMITED,
            "too many failed pass attempts, please try again later",
            headers={"Retry-After": str(ttl)},
        )


async def _record_failure(settings: Settings, redis_cache: aioredis.Redis, user_id: str) -> None:
    if not settings.rate_limit_enabled:
        return
    try:
        key = _fail_key(user_id)
        count = await redis_cache.incr(key)
        if count == 1:
            await redis_cache.expire(key, settings.pass_failure_lock_seconds)
        if count >= settings.pass_failure_lock_threshold:
            await redis_cache.set(
                _lock_key(user_id), "1", ex=settings.pass_failure_lock_seconds
            )
            await redis_cache.delete(key)
    except Exception as exc:  # noqa: BLE001
        logger.warning("pass failure counter skipped (redis error: %s)", type(exc).__name__)


async def _clear_failures(settings: Settings, redis_cache: aioredis.Redis, user_id: str) -> None:
    if not settings.rate_limit_enabled:
        return
    try:
        await redis_cache.delete(_fail_key(user_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("pass failure counter reset skipped (redis error: %s)", type(exc).__name__)


async def _guard(
    settings: Settings, redis_cache: aioredis.Redis, user_id: str
) -> None:
    # Preview and redeem share the same strict per-account bucket (5/min by default).
    await enforce_rate_limit(
        settings,
        redis_cache,
        bucket="pass_action_user",
        subject=user_id,
        limit=settings.pass_rate_limit_per_minute,
    )
    await _ensure_not_locked(settings, redis_cache, user_id)


def _pass_is_expired(pass_row: Pass, now: datetime) -> bool:
    return pass_row.redeem_deadline_at is not None and pass_row.redeem_deadline_at <= now


def _computed_pass_status(pass_row: Pass, now: datetime) -> str:
    if pass_row.status == "revoked":
        return "revoked"
    if pass_row.status in ("unused", "partial") and _pass_is_expired(pass_row, now):
        return "expired"
    return pass_row.status


async def _applicable_models(
    db: AsyncSession, pass_row: Pass
) -> tuple[list[PassApplicableModelOut], list[str]]:
    """Resolve preview labels; never leak draft/internal model names or keys."""
    if pass_row.scope_type == "unrestricted":
        rows = (
            await db.execute(
                select(ModelVersion, ModelSeries.slug)
                .join(ModelSeries, ModelVersion.series_id == ModelSeries.id)
                .where(ModelVersion.status.in_(PORTAL_VISIBLE_STATUSES))
                .order_by(ModelSeries.sort_order, ModelVersion.model_key)
            )
        ).all()
        models = [
            PassApplicableModelOut(
                target=f"model:{model.model_key}",
                series_slug=slug,
                model_key=model.model_key,
                name_zh=model.display_name_zh,
                name_en=model.display_name_en,
            )
            for model, slug in rows
        ]
        return models, []

    models: list[PassApplicableModelOut] = []
    visible_targets: list[str] = []
    for target in pass_row.allowed_targets or []:
        kind, _, value = target.partition(":")
        if kind == "series":
            series = await db.scalar(select(ModelSeries).where(ModelSeries.slug == value))
            if series is None:
                continue
            visible_count = await db.scalar(
                select(func.count())
                .select_from(ModelVersion)
                .where(
                    ModelVersion.series_id == series.id,
                    ModelVersion.status.in_(PORTAL_VISIBLE_STATUSES),
                )
            )
            if visible_count:
                visible_targets.append(target)
                models.append(
                    PassApplicableModelOut(
                        target=target,
                        series_slug=series.slug,
                        model_key=None,
                        name_zh=series.name_zh,
                        name_en=series.name_en,
                    )
                )
        elif kind == "model":
            model = await db.scalar(
                select(ModelVersion)
                .where(
                    ModelVersion.model_key == value,
                    ModelVersion.status.in_(PORTAL_VISIBLE_STATUSES),
                )
                .order_by(ModelVersion.created_at)
                .limit(1)
            )
            if model is not None:
                series = await db.get(ModelSeries, model.series_id)
                visible_targets.append(target)
                models.append(
                    PassApplicableModelOut(
                        target=target,
                        series_slug=series.slug if series else None,
                        model_key=model.model_key,
                        name_zh=model.display_name_zh,
                        name_en=model.display_name_en,
                    )
                )
    return models, visible_targets


async def preview_pass(
    db: AsyncSession,
    redis_cache: aioredis.Redis,
    settings: Settings,
    user: User,
    pass_plain: str,
) -> PassPreviewOut:
    await _guard(settings, redis_cache, user.id)
    now = utcnow()

    pass_hash = hash_pass_plain(pass_plain)
    pass_row = await db.scalar(select(Pass).where(Pass.pass_hash == pass_hash))
    if pass_row is None:
        await _record_failure(settings, redis_cache, user.id)
        raise AppError(404, ErrorCode.PASS_NOT_FOUND, "pass not found")

    if pass_row.status == "revoked":
        await _record_failure(settings, redis_cache, user.id)
        raise AppError(403, ErrorCode.PASS_REVOKED, "pass has been revoked")
    if _pass_is_expired(pass_row, now):
        await _record_failure(settings, redis_cache, user.id)
        raise AppError(410, ErrorCode.PASS_EXPIRED, "pass redeem deadline has passed")

    existing = await db.scalar(
        select(PassRedemption).where(
            PassRedemption.pass_id == pass_row.id, PassRedemption.user_id == user.id
        )
    )
    if existing is not None:
        await _record_failure(settings, redis_cache, user.id)
        raise AppError(409, ErrorCode.PASS_ALREADY_REDEEMED, "pass already redeemed by this account")
    if int(pass_row.activated_count) >= int(pass_row.max_activations):
        await _record_failure(settings, redis_cache, user.id)
        raise AppError(409, ErrorCode.PASS_EXHAUSTED, "pass activation limit reached")

    models, visible_targets = await _applicable_models(db, pass_row)
    await _clear_failures(settings, redis_cache, user.id)
    return PassPreviewOut(
        ticket_type=pass_row.ticket_type,
        duration_hours=int(pass_row.duration_hours),
        is_unlimited_quota=bool(pass_row.is_unlimited_quota),
        max_concurrency=int(pass_row.max_concurrency),
        quota_config=pass_row.quota_config,
        scope_type=pass_row.scope_type,
        allowed_targets=visible_targets,
        applicable_models=models,
    )


async def _replay_result(
    db: AsyncSession, redemption: PassRedemption, now: datetime
) -> RedeemResultOut:
    pass_row = await db.get(Pass, redemption.pass_id)
    ent = await db.get(Entitlement, redemption.entitlement_id)
    if pass_row is None or ent is None:
        raise AppError(500, ErrorCode.INTERNAL_ERROR, "redemption data is inconsistent")
    return RedeemResultOut(
        entitlement=build_entitlement_summary(
            ent, masked_pass=pass_row.masked_pass, now=now
        ),
        is_replayed=True,
    )


async def redeem_pass(
    db: AsyncSession,
    redis_cache: aioredis.Redis,
    settings: Settings,
    user: User,
    pass_plain: str,
    idempotency_key: str,
) -> RedeemResultOut:
    await _guard(settings, redis_cache, user.id)
    now = utcnow()
    user_id = user.id  # capture scalar: rollback expires ORM attributes

    # 1) Idempotency lookup first: same user + key returns the original result.
    replay = await db.scalar(
        select(PassRedemption).where(
            PassRedemption.user_id == user_id,
            PassRedemption.idempotency_key == idempotency_key,
        )
    )
    if replay is not None:
        return await _replay_result(db, replay, utcnow())

    pass_hash = hash_pass_plain(pass_plain)
    pass_row = await db.scalar(select(Pass).where(Pass.pass_hash == pass_hash))
    if pass_row is None:
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(404, ErrorCode.PASS_NOT_FOUND, "pass not found")
    pass_id_value = pass_row.id  # capture scalar before any rollback

    # Fixed lock order: lock the pass parent row first (current read), then children.
    locked_pass = await db.scalar(
        select(Pass).where(Pass.id == pass_id_value).with_for_update()
    )
    if locked_pass is None:
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(404, ErrorCode.PASS_NOT_FOUND, "pass not found")

    # Re-checks use locking (current) reads: under InnoDB REPEATABLE READ a
    # plain SELECT still sees the old snapshot even after waiting on the lock.
    replay = await db.scalar(
        select(PassRedemption)
        .where(
            PassRedemption.user_id == user_id,
            PassRedemption.idempotency_key == idempotency_key,
        )
        .with_for_update()
    )
    if replay is not None:
        replay_id = replay.id
        await db.rollback()  # release lock before reading the original result
        fresh = await db.get(PassRedemption, replay_id)
        if fresh is None:
            raise AppError(500, ErrorCode.INTERNAL_ERROR, "redemption data is inconsistent")
        return await _replay_result(db, fresh, utcnow())

    if locked_pass.status == "revoked":
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(403, ErrorCode.PASS_REVOKED, "pass has been revoked")
    if _pass_is_expired(locked_pass, now):
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(410, ErrorCode.PASS_EXPIRED, "pass redeem deadline has passed")

    existing_for_user = await db.scalar(
        select(PassRedemption)
        .where(
            PassRedemption.pass_id == pass_id_value,
            PassRedemption.user_id == user_id,
        )
        .with_for_update()
    )
    if existing_for_user is not None:
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(409, ErrorCode.PASS_ALREADY_REDEEMED, "pass already redeemed by this account")
    if int(locked_pass.activated_count) >= int(locked_pass.max_activations):
        await _record_failure(settings, redis_cache, user_id)
        raise AppError(409, ErrorCode.PASS_EXHAUSTED, "pass activation limit reached")

    redemption_id = new_uuid()
    entitlement_id = new_uuid()
    expires_at = now + timedelta(hours=int(locked_pass.duration_hours))
    masked_pass_value = locked_pass.masked_pass
    redemption = PassRedemption(
        id=redemption_id,
        pass_id=pass_id_value,
        user_id=user_id,
        entitlement_id=entitlement_id,
        idempotency_key=idempotency_key,
        created_at=now,
    )
    entitlement = Entitlement(
        id=entitlement_id,
        user_id=user_id,
        redemption_id=redemption_id,
        ticket_type=locked_pass.ticket_type,
        is_unlimited_quota=bool(locked_pass.is_unlimited_quota),
        max_concurrency=int(locked_pass.max_concurrency),
        scope_type=locked_pass.scope_type,
        allowed_targets=copy.deepcopy(list(locked_pass.allowed_targets or [])),
        quota_config=copy.deepcopy(locked_pass.quota_config),
        status=validate_entitlement_status("active"),
        starts_at=now,
        expires_at=expires_at,
        created_at=now,
    )
    try:
        db.add(redemption)
        await db.flush()
        db.add(entitlement)
        locked_pass.activated_count = int(locked_pass.activated_count) + 1
        if locked_pass.activated_count >= int(locked_pass.max_activations):
            locked_pass.status = "used"
        else:
            locked_pass.status = "partial"
        await db.commit()
    except IntegrityError:
        await db.rollback()
        replay = await db.scalar(
            select(PassRedemption).where(
                PassRedemption.user_id == user_id,
                PassRedemption.idempotency_key == idempotency_key,
            )
        )
        if replay is not None:
            return await _replay_result(db, replay, utcnow())
        already = await db.scalar(
            select(PassRedemption).where(
                PassRedemption.pass_id == pass_id_value, PassRedemption.user_id == user_id
            )
        )
        await _record_failure(settings, redis_cache, user_id)
        if already is not None:
            raise AppError(
                409, ErrorCode.PASS_ALREADY_REDEEMED, "pass already redeemed by this account"
            )
        raise AppError(409, ErrorCode.PASS_EXHAUSTED, "pass activation limit reached")

    await _clear_failures(settings, redis_cache, user_id)
    return RedeemResultOut(
        entitlement=build_entitlement_summary(
            entitlement, masked_pass=masked_pass_value, now=now
        ),
        is_replayed=False,
    )


async def get_entitlement_summaries(
    db: AsyncSession, user_id: str, now: datetime | None = None
) -> list:
    current = now or utcnow()
    rows = (
        await db.execute(
            select(Entitlement, Pass.masked_pass)
            .outerjoin(PassRedemption, Entitlement.redemption_id == PassRedemption.id)
            .outerjoin(Pass, PassRedemption.pass_id == Pass.id)
            .where(Entitlement.user_id == user_id)
            .order_by(Entitlement.starts_at.desc(), Entitlement.created_at.desc())
            .limit(100)
        )
    ).all()
    return [
        build_entitlement_summary(ent, masked_pass=masked, now=current)
        for ent, masked in rows
    ]


async def generate_pass_batch(
    db: AsyncSession,
    settings: Settings,
    admin: User,
    payload: PassBatchCreateRequest,
    *,
    ip: str | None,
) -> AdminPassGenerationOut:
    ticket_type = validate_pass_ticket_type(payload.ticket_type)
    scope_type = validate_pass_scope_type(payload.scope_type)
    allowed_targets = validate_allowed_targets(scope_type, payload.allowed_targets)
    duration_hours = validate_pass_duration_hours(ticket_type, payload.duration_hours)

    # Targets must reference existing series/models (admin may target draft/internal).
    for target in allowed_targets:
        kind, _, value = target.partition(":")
        if kind == "series":
            exists = await db.scalar(select(ModelSeries.id).where(ModelSeries.slug == value))
        else:
            exists = await db.scalar(select(ModelVersion.id).where(ModelVersion.model_key == value).limit(1))
        if exists is None:
            raise AppError(400, ErrorCode.VALIDATION_ERROR, f"unknown allowed target: {target}")

    is_unlimited = (
        ticket_type == "tide_pass"
        if payload.is_unlimited_quota is None
        else bool(payload.is_unlimited_quota)
    )
    max_concurrency = (
        3 if ticket_type == "tide_pass" else 1
    ) if payload.max_concurrency is None else int(payload.max_concurrency)

    quota_config = None
    if payload.quota_config is not None:
        quota_config = payload.quota_config.model_dump()
        quota_config["max_concurrency"] = max_concurrency
        validate_quota_config(quota_config)
    elif is_unlimited:
        quota_config = None
    elif ticket_type == "tide_pass":
        raise AppError(
            400,
            ErrorCode.VALIDATION_ERROR,
            "tide_pass with is_unlimited_quota=false requires quota_config",
        )
    else:
        quota_config = {**DEFAULT_SWELL_QUOTA, "max_concurrency": max_concurrency}
        validate_quota_config(quota_config)

    now = utcnow()
    batch_id = new_uuid()
    deadline = payload.redeem_deadline_at
    if deadline is not None and deadline.tzinfo is not None:
        from datetime import timezone

        deadline = deadline.astimezone(timezone.utc).replace(tzinfo=None)
    batch = PassBatch(
        id=batch_id,
        batch_name=payload.batch_name.strip(),
        note=(payload.note.strip() if payload.note else None) or None,
        ticket_type=ticket_type,
        scope_type=scope_type,
        allowed_targets=copy.deepcopy(allowed_targets),
        duration_hours=duration_hours,
        is_unlimited_quota=is_unlimited,
        max_concurrency=max_concurrency,
        quota_config=quota_config,
        is_canary_allowed=bool(payload.is_canary_allowed),
        quantity=int(payload.quantity),
        redeem_deadline_at=deadline,
        created_by=admin.id,
        created_at=now,
    )
    db.add(batch)
    await db.flush()

    seen_hashes: set[str] = set()
    pass_rows: list[Pass] = []
    pass_outputs: list[PassCreatedOut] = []
    base_url = settings.public_web_base_url.rstrip("/")
    for _ in range(int(payload.quantity)):
        while True:
            plain = generate_pass_plain()
            pass_hash = hash_pass_plain(plain)
            if pass_hash not in seen_hashes:
                seen_hashes.add(pass_hash)
                break
        masked = mask_pass_plain(plain)
        pass_id = new_uuid()
        pass_rows.append(
            Pass(
                id=pass_id,
                pass_batch_id=batch_id,
                ticket_type=ticket_type,
                pass_hash=pass_hash,
                masked_pass=masked,
                pass_plain_encrypted=encrypt_pass_plain(settings, plain),
                scope_type=scope_type,
                allowed_targets=copy.deepcopy(allowed_targets),
                duration_hours=duration_hours,
                redeem_deadline_at=deadline,
                max_activations=int(payload.max_activations),
                activated_count=0,
                is_unlimited_quota=is_unlimited,
                max_concurrency=max_concurrency,
                quota_config=copy.deepcopy(quota_config),
                is_canary_allowed=bool(payload.is_canary_allowed),
                status="unused",
                created_at=now,
            )
        )
        pass_outputs.append(
            PassCreatedOut(
                id=pass_id,
                pass_plain=plain,
                masked_pass=masked,
                invite_url=f"{base_url}/redeem?pass={plain}",
                status="unused",
            )
        )
    db.add_all(pass_rows)

    batch_out = PassBatchOut(
        id=batch.id,
        batch_name=batch.batch_name,
        note=batch.note,
        ticket_type=batch.ticket_type,
        scope_type=batch.scope_type,
        allowed_targets=list(batch.allowed_targets),
        duration_hours=batch.duration_hours,
        is_unlimited_quota=bool(batch.is_unlimited_quota),
        max_concurrency=batch.max_concurrency,
        quota_config=batch.quota_config,
        is_canary_allowed=bool(batch.is_canary_allowed),
        quantity=batch.quantity,
        activated_count=0,
        redeem_deadline_at=as_utc(batch.redeem_deadline_at),
        created_by=batch.created_by,
        created_at=as_utc(batch.created_at),
    )
    await write_audit_log(
        db,
        admin_user_id=admin.id,
        action="pass_batch.create",
        target_type="pass_batch",
        target_id=batch_id,
        before_json=None,
        after_json={
            "batch_name": batch.batch_name,
            "ticket_type": ticket_type,
            "scope_type": scope_type,
            "allowed_targets": allowed_targets,
            "quantity": int(payload.quantity),
            "duration_hours": duration_hours,
            "is_unlimited_quota": is_unlimited,
            "max_concurrency": max_concurrency,
            "is_canary_allowed": bool(payload.is_canary_allowed),
        },
        reason=None,
        ip=ip,
    )
    await db.commit()
    return AdminPassGenerationOut(batch=batch_out, passes=pass_outputs)


async def list_pass_batches(db: AsyncSession) -> PassBatchListOut:
    batches = (
        await db.scalars(select(PassBatch).order_by(PassBatch.created_at.desc()))
    ).all()
    counts = dict(
        (
            await db.execute(
                select(Pass.pass_batch_id, func.coalesce(func.sum(Pass.activated_count), 0))
                .group_by(Pass.pass_batch_id)
            )
        ).all()
    )
    items = [
        PassBatchOut(
            id=b.id,
            batch_name=b.batch_name,
            note=b.note,
            ticket_type=b.ticket_type,
            scope_type=b.scope_type,
            allowed_targets=list(b.allowed_targets or []),
            duration_hours=b.duration_hours,
            is_unlimited_quota=bool(b.is_unlimited_quota),
            max_concurrency=b.max_concurrency,
            quota_config=b.quota_config,
            is_canary_allowed=bool(b.is_canary_allowed),
            quantity=b.quantity,
            activated_count=int(counts.get(b.id, 0)),
            redeem_deadline_at=as_utc(b.redeem_deadline_at),
            created_by=b.created_by,
            created_at=as_utc(b.created_at),
        )
        for b in batches
    ]
    return PassBatchListOut(items=items)


async def list_passes(
    db: AsyncSession,
    *,
    batch_id: str | None = None,
    ticket_type: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PassListOut:
    now = utcnow()
    conditions = []
    if batch_id:
        conditions.append(Pass.pass_batch_id == batch_id)
    if ticket_type:
        conditions.append(Pass.ticket_type == validate_pass_ticket_type(ticket_type))
    if status:
        validated = validate_pass_status(status)
        if validated == "expired":
            conditions.append(Pass.status.in_(("unused", "partial")))
            conditions.append(Pass.redeem_deadline_at.is_not(None))
            conditions.append(Pass.redeem_deadline_at <= now)
        elif validated in ("unused", "partial"):
            conditions.append(Pass.status == validated)
            conditions.append(
                (Pass.redeem_deadline_at.is_(None)) | (Pass.redeem_deadline_at > now)
            )
        else:
            conditions.append(Pass.status == validated)

    total = await db.scalar(select(func.count()).select_from(Pass).where(*conditions))
    rows = (
        await db.scalars(
            select(Pass)
            .where(*conditions)
            .order_by(Pass.created_at.desc(), Pass.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    items = [
        PassListItemOut(
            id=p.id,
            batch_id=p.pass_batch_id,
            masked_pass=p.masked_pass,
            ticket_type=p.ticket_type,
            status=_computed_pass_status(p, now),
            max_activations=int(p.max_activations),
            activated_count=int(p.activated_count),
            duration_hours=int(p.duration_hours),
            scope_type=p.scope_type,
            allowed_targets=list(p.allowed_targets or []),
            is_unlimited_quota=bool(p.is_unlimited_quota),
            max_concurrency=int(p.max_concurrency),
            redeem_deadline_at=as_utc(p.redeem_deadline_at),
            created_at=as_utc(p.created_at),
        )
        for p in rows
    ]
    return PassListOut(items=items, total=int(total or 0))


__all__ = [
    "compute_entitlement_status",
    "generate_pass_batch",
    "get_entitlement_summaries",
    "list_pass_batches",
    "list_passes",
    "preview_pass",
    "redeem_pass",
]
