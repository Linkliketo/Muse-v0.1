"""Public realtime WebSocket endpoint: GET /ws/v1/sessions/{session_id}?token=...

Implements contracts/ws-protocol.md (v0.1.0) and bridges to the internal
Muse-model stream WS (contracts/internal-model-api.md §5 v0.3-M3).
"""

from __future__ import annotations

import asyncio
import json
import logging
import struct
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.core.errors import AppError, ErrorCode
from app.core.ids import normalize_uuid
from app.core.security import ACCESS_TOKEN_TYPE, decode_token
from app.core.time import utcnow
from app.models.entities import PersonaProfile, Session, User
from app.services.model_bridge import BridgeStream, BridgeStreamClosed
from app.services.session_service import create_worker_session
from app.services.turn_service import increment_usage

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_TEXT_FRAME_BYTES = 16 * 1024
MAX_UPLINK_PCM_BYTES = 64 * 1024
MAX_UPLINK_TIMESTAMP_MS = 24 * 60 * 60 * 1000

PUBLIC_ERROR_MESSAGES = {
    "VALIDATION_ERROR": "invalid request",
    "INTERNAL_ERROR": "internal server error",
    "MODEL_UNAVAILABLE": "model service unavailable",
    "MODEL_NOT_AVAILABLE": "model is not available",
    "MODEL_UNSUPPORTED_MODE": "unsupported model mode",
    "QUEUE_BUSY": "model service is busy, please try again later",
    "QUEUE_FULL": "model queue is full, please try again later",
    "QUOTA_EXCEEDED": "quota exceeded",
    "AUTH_RATE_LIMITED": "too many requests, please try again later",
    "CONSENT_NOT_VERIFIED": "voice consent is not verified",
    "PASS_REQUIRED": "an active pass entitlement is required",
    "ENTITLEMENT_EXPIRED": "pass entitlement has expired",
}
READY_FRAME_LIMIT = 64

PUBLIC_ERROR_CODES = {
    "VALIDATION_ERROR",
    "INTERNAL_ERROR",
    "RESOURCE_NOT_FOUND",
    "AUTH_REQUIRED",
    "AUTH_INVALID_CREDENTIALS",
    "AUTH_EMAIL_TAKEN",
    "AUTH_TOKEN_INVALID",
    "AUTH_TOKEN_EXPIRED",
    "AUTH_FORBIDDEN",
    "AUTH_RATE_LIMITED",
    "AUTH_CODE_INVALID",
    "AUTH_CODE_EXPIRED",
    "EMAIL_SEND_FAILED",
    "CONSENT_NOT_VERIFIED",
    "CONSENT_CHALLENGE_INVALID",
    "CONSENT_VERIFICATION_FAILED",
    "MODEL_NOT_FOUND",
    "MODEL_NOT_AVAILABLE",
    "MODEL_UNSUPPORTED_MODE",
    "MODEL_UNAVAILABLE",
    "PASS_LOGIN_REQUIRED",
    "PASS_REQUIRED",
    "PASS_NOT_FOUND",
    "PASS_EXPIRED",
    "PASS_ALREADY_REDEEMED",
    "PASS_EXHAUSTED",
    "PASS_REVOKED",
    "PASS_APPLICATION_PENDING",
    "PASS_APPLICATION_NOT_PENDING",
    "PASS_GRANT_UNAVAILABLE",
    "ENTITLEMENT_REQUIRED",
    "ENTITLEMENT_EXPIRED",
    "QUOTA_EXCEEDED",
    "QUEUE_BUSY",
    "QUEUE_FULL",
    "QUEUE_TIMEOUT",
    "FILE_INVALID_TYPE",
    "FILE_TOO_LARGE",
}


class ClientProtocolError(Exception):
    def __init__(self, code: str, message: str, close_code: int = 4400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.close_code = close_code


class MessageTooBigError(Exception):
    pass


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


def _map_error_code(code: Any) -> str:
    if isinstance(code, str) and code in PUBLIC_ERROR_CODES:
        return code
    if code == "NOT_FOUND":
        return "MODEL_UNAVAILABLE"
    return "MODEL_UNAVAILABLE"


def _public_error_message(code: str) -> str:
    return PUBLIC_ERROR_MESSAGES.get(code, "request failed")


async def _safe_close(websocket: WebSocket, code: int) -> None:
    try:
        await websocket.close(code=code)
    except Exception:  # noqa: BLE001 - already closed
        pass


async def _send_error_and_close(
    websocket: WebSocket, code: str, message: str, close_code: int
) -> None:
    try:
        await websocket.send_text(
            _json({"type": "error", "code": _map_error_code(code), "message": message})
        )
    except Exception:  # noqa: BLE001
        pass
    await _safe_close(websocket, close_code)


async def _settle_usage(app, user_id: str, audio_duration_ms: int) -> None:
    try:
        async with app.state.resources.session_factory() as db:
            await increment_usage(
                db,
                user_id=user_id,
                usage_date=utcnow().date(),
                duration_ms=audio_duration_ms,
            )
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - settlement failure must not kill stream
        logger.warning("realtime usage settlement failed: %s", type(exc).__name__)


async def _mark_session_closed(app, session_id: str) -> bool:
    try:
        async with app.state.resources.session_factory() as db:
            row = await db.get(Session, session_id)
            if row is not None and row.status != "closed":
                now = utcnow()
                row.status = "closed"
                row.closed_at = now
                row.updated_at = now
                await db.commit()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("realtime session close update failed: %s", type(exc).__name__)
        return False


async def _cleanup_session(
    app,
    stream: BridgeStream | None,
    bridge,
    worker_session_id: str | None,
    session_id: str | None,
) -> bool:
    """Best-effort upstream cleanup; runs off the client-close path.

    Returns True only when the DB closed state was persisted (or there is no
    session row to persist), so the closed-session tombstone can be released
    safely without opening a reconnect window on DB failure.
    """
    if stream is not None:
        try:
            await asyncio.wait_for(stream.close(), timeout=2.0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("realtime cleanup stream close failed: %s", type(exc).__name__)
    if worker_session_id:
        try:
            await asyncio.wait_for(bridge.close_session(worker_session_id), timeout=2.0)
        except Exception as exc:  # noqa: BLE001 - cleanup must never hang
            logger.warning("realtime cleanup bridge delete failed: %s", type(exc).__name__)
    if session_id:
        try:
            return bool(await asyncio.wait_for(_mark_session_closed(app, session_id), timeout=3.0))
        except Exception as exc:  # noqa: BLE001
            logger.warning("realtime cleanup mark closed failed: %s", type(exc).__name__)
            return False
    return True


def _schedule_session_cleanup(
    app,
    stream: BridgeStream | None,
    bridge,
    worker_session_id: str | None,
    session_id: str | None,
) -> None:
    """Schedule cleanup in the background so WS close/next connect never waits on it."""
    tasks = getattr(app.state, "realtime_cleanup_tasks", None)
    if tasks is None:
        tasks = set()
        app.state.realtime_cleanup_tasks = tasks
    task = asyncio.create_task(
        _cleanup_session(app, stream, bridge, worker_session_id, session_id)
    )
    tasks.add(task)

    def _done(t: asyncio.Task) -> None:
        tasks.discard(t)
        persisted = False
        if not t.cancelled():
            exc = t.exception()
            if exc is not None:
                logger.warning("realtime cleanup task failed: %s", type(exc).__name__)
            else:
                persisted = bool(t.result())
        if session_id and persisted:
            closed = getattr(app.state, "closed_realtime_sessions", None)
            if closed is not None:
                closed.discard(session_id)
        elif session_id:
            # DB close failed: keep the in-memory tombstone so reconnect stays
            # rejected (VALIDATION_ERROR + 4400) instead of briefly re-opening.
            logger.warning("realtime closed tombstone retained after cleanup failure")

    task.add_done_callback(_done)


@router.websocket("/ws/v1/sessions/{session_id}")
async def realtime_session_ws(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    app = websocket.app
    settings = app.state.settings
    resources = app.state.resources
    bridge = app.state.model_bridge
    storage = app.state.storage

    close_code = 1000
    stream: BridgeStream | None = None
    worker_session_id: str | None = None
    session_id_str: str | None = None
    active_registered = False

    try:
        token = websocket.query_params.get("token")
        if not token:
            await _safe_close(websocket, 4401)
            return
        try:
            payload = decode_token(token, ACCESS_TOKEN_TYPE, settings)
        except AppError:
            await _safe_close(websocket, 4401)
            return
        sub = payload.get("sub")
        canonical = normalize_uuid(session_id)
        if not isinstance(sub, str) or canonical is None:
            await _safe_close(websocket, 4403)
            return

        async with resources.session_factory() as db:
            user = await db.get(User, sub)
            if user is None or user.status != "active":
                await _safe_close(websocket, 4401)
                return
            session_row = await db.scalar(
                select(Session).where(
                    Session.id == canonical, Session.user_id == user.id
                )
            )
            if session_row is None:
                await _safe_close(websocket, 4403)
                return
            if session_row.delivery_type != "realtime_stream":
                await _send_error_and_close(
                    websocket,
                    "MODEL_UNSUPPORTED_MODE",
                    "session delivery_type is not realtime_stream",
                    4400,
                )
                return
            closed_sessions = getattr(app.state, "closed_realtime_sessions", None)
            if session_row.status == "closed" or (
                closed_sessions is not None and session_row.id in closed_sessions
            ):
                await _send_error_and_close(
                    websocket, "VALIDATION_ERROR", "session is closed", 4400
                )
                return
            user_id = user.id
            session_id_str = session_row.id
            persona_profile_id = session_row.persona_profile_id
            worker_session_id = session_row.worker_session_id
            locale = session_row.locale

        active_sessions = getattr(app.state, "active_realtime_sessions", None)
        if active_sessions is None:
            active_sessions = set()
            app.state.active_realtime_sessions = active_sessions
        if session_id_str in active_sessions:
            await _send_error_and_close(
                websocket,
                "VALIDATION_ERROR",
                "session already has an active stream",
                4400,
            )
            return
        active_sessions.add(session_id_str)
        active_registered = True

        # --- wait for first session.start message (10s timeout) ---
        try:
            first = await asyncio.wait_for(
                websocket.receive(), timeout=settings.realtime_start_timeout_seconds
            )
        except asyncio.TimeoutError:
            await _safe_close(websocket, 4400)
            return
        if first.get("type") == "websocket.disconnect":
            return
        first_text = first.get("text")
        if not isinstance(first_text, str):
            await _send_error_and_close(
                websocket,
                "VALIDATION_ERROR",
                "first message must be session.start JSON",
                4400,
            )
            return
        if len(first_text.encode("utf-8")) > MAX_TEXT_FRAME_BYTES:
            await _safe_close(websocket, 1009)
            return
        try:
            start_msg = json.loads(first_text)
        except ValueError:
            await _send_error_and_close(websocket, "VALIDATION_ERROR", "invalid JSON", 4400)
            return
        if not isinstance(start_msg, dict) or start_msg.get("type") != "session.start":
            await _send_error_and_close(
                websocket, "VALIDATION_ERROR", "first message must be session.start", 4400
            )
            return
        if start_msg.get("sample_rate") != 16000:
            await _send_error_and_close(
                websocket, "VALIDATION_ERROR", "sample_rate must be 16000", 4400
            )
            return
        req_profile = start_msg.get("persona_profile_id")
        if req_profile is not None and str(req_profile) != persona_profile_id:
            await _send_error_and_close(
                websocket,
                "VALIDATION_ERROR",
                "persona_profile_id does not match session",
                4400,
            )
            return

        # --- ensure worker session exists (legacy sessions created before M2/M3) ---
        if not worker_session_id:
            try:
                async with resources.session_factory() as db:
                    row = await db.get(Session, session_id_str)
                    profile = await db.get(PersonaProfile, persona_profile_id)
                    if row is None or profile is None:
                        raise AppError(
                            503, ErrorCode.MODEL_UNAVAILABLE, "session profile unavailable"
                        )
                    worker_session_id = await create_worker_session(
                        bridge,
                        storage,
                        session_id=session_id_str,
                        profile=profile,
                        locale=locale,
                    )
                    row.worker_session_id = worker_session_id
                    row.updated_at = utcnow()
                    await db.commit()
            except AppError as exc:
                await _send_error_and_close(
                    websocket, "MODEL_UNAVAILABLE", exc.message or "model service unavailable", 1011
                )
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("realtime worker session create failed: %s", type(exc).__name__)
                await _send_error_and_close(
                    websocket, "MODEL_UNAVAILABLE", "model service unavailable", 1011
                )
                return

        # --- open internal bridge WS + handshake ---
        try:
            stream = await bridge.open_stream(worker_session_id)
        except AppError as exc:
            await _send_error_and_close(
                websocket, "MODEL_UNAVAILABLE", exc.message or "model service unavailable", 1011
            )
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("realtime bridge stream open failed: %s", type(exc).__name__)
            await _send_error_and_close(
                websocket, "MODEL_UNAVAILABLE", "model service unavailable", 1011
            )
            return

        try:
            await stream.send_text(_json({"type": "session.start", "sample_rate": 16000}))
            async with asyncio.timeout(settings.realtime_ready_timeout_seconds):
                frames_seen = 0
                while True:
                    message = await stream.recv()
                    frames_seen += 1
                    if frames_seen > READY_FRAME_LIMIT:
                        raise TimeoutError
                    if isinstance(message, (bytes, bytearray)):
                        continue
                    try:
                        inner = json.loads(message)
                    except ValueError:
                        continue
                    if not isinstance(inner, dict):
                        continue
                    inner_type = inner.get("type")
                    if inner_type == "session.ready":
                        break
                    if inner_type == "error":
                        code = _map_error_code(inner.get("code"))
                        logger.warning(
                            "bridge handshake error code=%s detail=%s",
                            inner.get("code"),
                            str(inner.get("message"))[:300],
                        )
                        await _send_error_and_close(
                            websocket,
                            code,
                            _public_error_message(code),
                            1011,
                        )
                        return
        except TimeoutError:
            await _send_error_and_close(
                websocket, "MODEL_UNAVAILABLE", "model stream did not become ready", 1011
            )
            return
        except BridgeStreamClosed:
            await _send_error_and_close(
                websocket, "MODEL_UNAVAILABLE", "model stream closed before ready", 1011
            )
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("realtime bridge handshake failed: %s", type(exc).__name__)
            await _send_error_and_close(
                websocket, "MODEL_UNAVAILABLE", "model stream handshake failed", 1011
            )
            return

        await websocket.send_text(
            _json({"type": "session.ready", "session_id": session_id_str})
        )

        state: dict[str, Any] = {
            "current_reply_id": None,
            "interrupted": set(),
            "settled": set(),
            "seen_reply_ids": set(),
            "dropped_uplink_while_reply": 0,
            "duplicate_reply_starts": 0,
        }

        async def client_loop() -> None:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    data = message["bytes"]
                    if not isinstance(data, (bytes, bytearray)) or len(data) < 12:
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "binary frame shorter than 12-byte header"
                        )
                    data = bytes(data)
                    if data[1:4] != b"\x00\x00\x00":
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "reserved header bytes must be zero"
                        )
                    frame_type, ts = struct.unpack(">B3xQ", data[:12])
                    if frame_type != 0x01:
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "uplink binary frame_type must be 0x01"
                        )
                    payload_len = len(data) - 12
                    if payload_len > MAX_UPLINK_PCM_BYTES:
                        raise MessageTooBigError()
                    if payload_len == 0 or payload_len % 2 != 0:
                        raise ClientProtocolError(
                            "VALIDATION_ERROR",
                            "uplink PCM payload must be a non-empty even byte length",
                        )
                    if ts > MAX_UPLINK_TIMESTAMP_MS:
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "timestamp_ms is out of range"
                        )
                    # Guard: while a reply is active, ignore client mic frames at the
                    # backend (bridge already ignores them). This prevents stale/echo
                    # audio from queuing up or triggering an extra VAD turn.
                    if state["current_reply_id"] is not None:
                        state["dropped_uplink_while_reply"] += 1
                        continue
                    assert stream is not None
                    await stream.send_bytes(data)
                    continue
                text = message.get("text")
                if text is None:
                    continue
                if len(text.encode("utf-8")) > MAX_TEXT_FRAME_BYTES:
                    raise MessageTooBigError()
                try:
                    obj = json.loads(text)
                except ValueError as exc:
                    raise ClientProtocolError("VALIDATION_ERROR", "invalid JSON") from exc
                if not isinstance(obj, dict):
                    raise ClientProtocolError("VALIDATION_ERROR", "message must be an object")
                mtype = obj.get("type")
                if mtype == "session.ping":
                    ctm = obj.get("client_time_ms")
                    if not isinstance(ctm, int) or isinstance(ctm, bool) or ctm < 0:
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "client_time_ms must be a non-negative integer"
                        )
                    await websocket.send_text(
                        _json({"type": "session.pong", "client_time_ms": ctm})
                    )
                elif mtype == "session.interrupt":
                    reason = obj.get("reason")
                    if reason is not None and reason != "user_barge_in":
                        raise ClientProtocolError(
                            "VALIDATION_ERROR", "invalid interrupt reason"
                        )
                    current = state["current_reply_id"]
                    if isinstance(current, str):
                        state["interrupted"].add(current)
                    payload: dict[str, Any] = {"type": "session.interrupt"}
                    if reason is not None:
                        payload["reason"] = reason
                    assert stream is not None
                    await stream.send_text(_json(payload))
                elif mtype == "session.start":
                    raise ClientProtocolError(
                        "VALIDATION_ERROR", "session.start already completed"
                    )
                else:
                    raise ClientProtocolError(
                        "VALIDATION_ERROR", f"unsupported message type: {mtype}"
                    )

        async def bridge_loop() -> None:
            assert stream is not None
            while True:
                message = await stream.recv()
                if isinstance(message, (bytes, bytearray)):
                    data = bytes(message)
                    if len(data) < 12:
                        continue
                    frame_type = data[0]
                    if frame_type not in (0x02, 0x03):
                        continue
                    await websocket.send_bytes(data)
                    continue
                try:
                    obj = json.loads(message)
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                mtype = obj.get("type")
                if mtype == "reply.start":
                    rid = obj.get("reply_id")
                    if not isinstance(rid, str) or not rid:
                        continue
                    if state["current_reply_id"] is not None or rid in state["seen_reply_ids"]:
                        state["duplicate_reply_starts"] += 1
                        logger.warning(
                            "realtime duplicate reply.start ignored reply_id=%s active_reply_id=%s",
                            rid,
                            state["current_reply_id"],
                        )
                        continue
                    state["current_reply_id"] = rid
                    state["seen_reply_ids"].add(rid)
                    logger.info("realtime reply.start reply_id=%s", rid)
                    await websocket.send_text(_json({"type": "reply.start", "reply_id": rid}))
                elif mtype == "reply.text_delta":
                    rid = obj.get("reply_id")
                    delta = obj.get("delta")
                    is_final = obj.get("is_final")
                    if (
                        not isinstance(rid, str)
                        or not rid
                        or not isinstance(delta, str)
                        or not isinstance(is_final, bool)
                    ):
                        continue
                    # Read-only caption: forward only, never log content.
                    await websocket.send_text(
                        _json(
                            {
                                "type": "reply.text_delta",
                                "reply_id": rid,
                                "delta": delta,
                                "is_final": is_final,
                            }
                        )
                    )
                elif mtype == "reply.interrupted":
                    rid = obj.get("reply_id")
                    if not isinstance(rid, str) or not rid:
                        continue
                    state["interrupted"].add(rid)
                    if state["current_reply_id"] == rid:
                        state["current_reply_id"] = None
                    logger.info(
                        "realtime reply.interrupted reply_id=%s dropped_uplink_frames=%s",
                        rid,
                        state["dropped_uplink_while_reply"],
                    )
                    await websocket.send_text(
                        _json({"type": "reply.interrupted", "reply_id": rid})
                    )
                elif mtype == "reply.done":
                    rid = obj.get("reply_id")
                    duration = obj.get("audio_duration_ms")
                    if (
                        not isinstance(rid, str)
                        or not rid
                        or not isinstance(duration, int)
                        or isinstance(duration, bool)
                        or duration < 0
                    ):
                        continue
                    await websocket.send_text(
                        _json(
                            {
                                "type": "reply.done",
                                "reply_id": rid,
                                "audio_duration_ms": duration,
                            }
                        )
                    )
                    if state["current_reply_id"] == rid:
                        state["current_reply_id"] = None
                    logger.info(
                        "realtime reply.done reply_id=%s duration_ms=%s dropped_uplink_frames=%s",
                        rid,
                        duration,
                        state["dropped_uplink_while_reply"],
                    )
                    if rid not in state["interrupted"] and rid not in state["settled"]:
                        state["settled"].add(rid)
                        settle_task = asyncio.create_task(
                            _settle_usage(app, user_id, duration)
                        )
                        await asyncio.shield(settle_task)
                elif mtype == "error":
                    code = _map_error_code(obj.get("code"))
                    logger.warning(
                        "bridge stream error code=%s detail=%s",
                        obj.get("code"),
                        str(obj.get("message"))[:300],
                    )
                    await websocket.send_text(
                        _json(
                            {
                                "type": "error",
                                "code": code,
                                "message": _public_error_message(code),
                            }
                        )
                    )
                elif mtype in ("session.ready", "session.pong"):
                    continue
                else:
                    continue

        tasks = [asyncio.create_task(client_loop()), asyncio.create_task(bridge_loop())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            if task.cancelled():
                continue
            exc = task.exception()
            if exc is None or isinstance(exc, WebSocketDisconnect):
                continue
            if isinstance(exc, ClientProtocolError):
                close_code = exc.close_code
                await _send_error_and_close(websocket, exc.code, exc.message, exc.close_code)
            elif isinstance(exc, MessageTooBigError):
                close_code = 1009
                await _safe_close(websocket, 1009)
            elif isinstance(exc, BridgeStreamClosed):
                close_code = 1011
                await _send_error_and_close(
                    websocket, "MODEL_UNAVAILABLE", "model stream closed unexpectedly", 1011
                )
            else:
                logger.warning("realtime ws loop error: %s", type(exc).__name__)
                close_code = 1011
                await _send_error_and_close(
                    websocket, "MODEL_UNAVAILABLE", "connection error", 1011
                )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    except WebSocketDisconnect:
        close_code = 1000
    except Exception as exc:  # noqa: BLE001
        logger.warning("realtime ws handler error: %s", type(exc).__name__)
        close_code = 1011
    finally:
        if active_registered and session_id_str:
            active_sessions = getattr(app.state, "active_realtime_sessions", None)
            if active_sessions is not None:
                active_sessions.discard(session_id_str)
        if session_id_str:
            closed = getattr(app.state, "closed_realtime_sessions", None)
            if closed is None:
                closed = set()
                app.state.closed_realtime_sessions = closed
            closed.add(session_id_str)
        if session_id_str or stream is not None or worker_session_id:
            _schedule_session_cleanup(
                app, stream, bridge, worker_session_id, session_id_str
            )
        await _safe_close(websocket, close_code)
