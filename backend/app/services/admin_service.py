"""Admin model lifecycle management + audit logging (PRD Ch9)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.time import as_utc, utcnow
from app.core.validation import (
    validate_access_type,
    validate_model_status,
    validate_quota_config,
)
from app.models.entities import ModelSeries, ModelVersion, User
from app.schemas.admin import AdminModelPatchRequest
from app.schemas.model import AdminModelOut
from app.services.audit_service import write_audit_log

AUDITED_FIELDS = (
    "status",
    "access_type",
    "is_guest_allowed",
    "is_download_allowed",
    "is_mock",
    "engine_config",
    "free_guest_quota",
    "free_user_quota",
    "default_quota_config",
)


async def _admin_model_out(db: AsyncSession, model: ModelVersion) -> AdminModelOut:
    series = await db.get(ModelSeries, model.series_id)
    slug = series.slug if series else ""
    return AdminModelOut(
        id=model.id,
        model_key=model.model_key,
        version_tag=model.version_tag,
        series_slug=slug,
        display_name_zh=model.display_name_zh,
        display_name_en=model.display_name_en,
        description_zh=model.description_zh,
        description_en=model.description_en,
        status=model.status,
        access_type=model.access_type,
        is_guest_allowed=bool(model.is_guest_allowed),
        is_download_allowed=bool(model.is_download_allowed),
        is_mock=bool(model.is_mock),
        free_guest_quota=model.free_guest_quota,
        free_user_quota=model.free_user_quota,
        default_quota_config=model.default_quota_config,
        interaction_mode=model.interaction_mode,
        delivery_types=list(model.delivery_types or []),
        input_modalities=list(model.input_modalities or []),
        output_modalities=list(model.output_modalities or []),
        output_video_mode=model.output_video_mode,
        is_zh_supported=bool(model.is_zh_supported),
        provider_type=model.provider_type,
        adapter_type=model.adapter_type,
        render_mode=model.render_mode,
        # Admin can preview draft/internal/maintenance; archived is read-only.
        can_use_now=model.status != "archived",
        required_action="coming_soon" if model.status == "archived" else "none",
        engine_config=model.engine_config,
        request_timeout_ms=model.request_timeout_ms,
        created_at=as_utc(model.created_at),
        updated_at=as_utc(model.updated_at),
    )


def _snapshot(model: ModelVersion) -> dict[str, Any]:
    return {
        "status": model.status,
        "access_type": model.access_type,
        "is_guest_allowed": bool(model.is_guest_allowed),
        "is_download_allowed": bool(model.is_download_allowed),
        "is_mock": bool(model.is_mock),
        "engine_config": model.engine_config,
        "free_guest_quota": model.free_guest_quota,
        "free_user_quota": model.free_user_quota,
        "default_quota_config": model.default_quota_config,
    }


async def list_admin_models(db: AsyncSession) -> list[AdminModelOut]:
    models = (
        await db.scalars(
            select(ModelVersion).order_by(ModelVersion.created_at, ModelVersion.model_key)
        )
    ).all()
    return [await _admin_model_out(db, model) for model in models]


async def get_admin_model(db: AsyncSession, model_id: str) -> AdminModelOut:
    model = await db.get(ModelVersion, str(model_id))
    if model is None:
        raise AppError(404, ErrorCode.MODEL_NOT_FOUND, "model not found")
    return await _admin_model_out(db, model)


async def update_admin_model(
    db: AsyncSession,
    admin: User,
    model_id: str,
    payload: AdminModelPatchRequest,
    *,
    ip: str | None,
) -> AdminModelOut:
    updates = payload.update_fields()
    if not updates:
        raise AppError(
            400,
            ErrorCode.VALIDATION_ERROR,
            "at least one updatable field is required (reason alone is not a change)",
        )
    model = await db.get(ModelVersion, str(model_id))
    if model is None:
        raise AppError(404, ErrorCode.MODEL_NOT_FOUND, "model not found")

    before = _snapshot(model)
    for field, value in updates.items():
        if field == "status":
            value = validate_model_status(value)
        elif field == "access_type":
            value = validate_access_type(value)
        elif field in ("free_guest_quota", "free_user_quota", "default_quota_config"):
            if value is not None:
                value = value if isinstance(value, dict) else value.model_dump()
                validate_quota_config(value, field=field)
        elif field in ("is_guest_allowed", "is_download_allowed", "is_mock"):
            value = bool(value)
        setattr(model, field, value)
    after = _snapshot(model)

    if before == after:
        # No-op update: return current state without writing an empty audit entry.
        return await _admin_model_out(db, model)

    model.updated_at = utcnow()
    await write_audit_log(
        db,
        admin_user_id=admin.id,
        action="model.update",
        target_type="model_version",
        target_id=model.id,
        before_json=before,
        after_json=after,
        reason=payload.reason,
        ip=ip,
    )
    await db.commit()
    return await _admin_model_out(db, model)
