"""Validate the frozen-candidate contracts in /contracts against schemas."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import jsonschema
import pytest
import yaml
from openapi_spec_validator import validate as validate_openapi

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


def _load_openapi() -> dict:
    return yaml.safe_load((CONTRACTS_DIR / "openapi.yaml").read_text(encoding="utf-8"))


def test_openapi_is_valid_3_1() -> None:
    spec = _load_openapi()
    validate_openapi(spec)
    assert spec["openapi"].startswith("3.1")
    assert spec["info"]["version"] in ("0.4.0-draft", "0.4.0")


def test_openapi_covers_required_contract_paths() -> None:
    paths = _load_openapi()["paths"]
    required = [
        ("get", "/api/v1/health"),
        ("get", "/api/v1/models"),
        ("post", "/api/v1/auth/register"),
        ("post", "/api/v1/auth/login"),
        ("post", "/api/v1/auth/refresh"),
        ("get", "/api/v1/persona-profiles"),
        ("post", "/api/v1/persona-profiles"),
        ("get", "/api/v1/persona-profiles/{id}"),
        ("delete", "/api/v1/persona-profiles/{id}"),
        ("post", "/api/v1/persona-profiles/{id}/voice-consent/start"),
        ("post", "/api/v1/persona-profiles/{id}/voice-consent/verify"),
        ("post", "/api/v1/sessions"),
        ("post", "/api/v1/sessions/{id}/turn-mp4"),
        ("get", "/api/v1/admin/models"),
        ("get", "/api/v1/admin/models/{id}"),
        ("patch", "/api/v1/admin/models/{id}"),
        ("post", "/api/v1/passes/preview"),
        ("post", "/api/v1/passes/redeem"),
        ("get", "/api/v1/account/summary"),
        ("post", "/api/v1/series/{slug}/subscribe"),
        ("get", "/api/v1/admin/passes"),
        ("post", "/api/v1/admin/passes"),
        ("get", "/api/v1/admin/passes/batches"),
    ]
    for method, path in required:
        assert path in paths, f"missing path {path}"
        assert method in paths[path], f"missing {method.upper()} {path}"


def test_openapi_datastore_docs_use_mysql57plus() -> None:
    spec = _load_openapi()
    description = spec["info"]["description"]
    assert "MySQL 5.7+" in description
    assert "MySQL 8" not in description
    assert "PostgreSQL" not in description
    assert "PostgreSQL" not in spec["paths"]["/api/v1/health"]["get"]["description"]


def test_openapi_v020_additions() -> None:
    schemas = _load_openapi()["components"]["schemas"]
    for schema_name in ("ModelSummary", "SessionCreated", "TurnMp4Response"):
        required = schemas[schema_name]["required"]
        assert "is_ai_generated" in required
        assert "non_commercial_notice" in required
    assert sorted(schemas["QuotaConfig"]["required"]) == [
        "daily_turns",
        "daily_video_seconds",
        "max_concurrency",
    ]
    assert schemas["PassTicketType"]["enum"] == ["tide_pass", "swell_pass"]
    assert schemas["PassScopeType"]["enum"] == ["restricted", "unrestricted"]
    assert "reason" in schemas["AdminModelPatchRequest"]["properties"]
    assert "model_version_id" in schemas["SessionCreateRequest"]["properties"]
    assert "model_version_id" in schemas["SessionCreated"]["required"]
    error_codes = schemas["ErrorResponse"]["properties"]["code"]["enum"]
    for code in (
        "PASS_LOGIN_REQUIRED",
        "PASS_NOT_FOUND",
        "PASS_ALREADY_REDEEMED",
        "PASS_EXPIRED",
        "PASS_EXHAUSTED",
        "PASS_REVOKED",
        "PASS_REQUIRED",
        "QUOTA_EXCEEDED",
    ):
        assert code in error_codes


def test_openapi_enums_and_naming_constraints() -> None:
    schemas = _load_openapi()["components"]["schemas"]
    assert schemas["InteractionMode"]["enum"] == ["voice_direct", "cascade"]
    assert schemas["DeliveryType"]["enum"] == ["realtime_stream", "turn_mp4"]
    assert schemas["AccessType"]["enum"] == ["free", "pass_required"]
    model_summary = schemas["ModelSummary"]
    assert model_summary["properties"]["render_mode"]["enum"] == ["video_mp4"]
    assert model_summary["properties"]["output_video_mode"]["enum"] == ["2d_video", None]
    assert model_summary["properties"]["output_modalities"]["items"]["enum"] == [
        "text",
        "audio",
        "video",
    ]
    error_codes = schemas["ErrorResponse"]["properties"]["code"]["enum"]
    assert "CONSENT_NOT_VERIFIED" in error_codes
    for prefix in ("AUTH_", "PASS_", "MODEL_", "QUEUE_", "CONSENT_"):
        assert any(code.startswith(prefix) for code in error_codes), prefix
    raw = (CONTRACTS_DIR / "openapi.yaml").read_text(encoding="utf-8").lower()
    assert "cteg" not in raw
    assert "flame" not in raw


def test_ws_messages_schema_valid_and_accepts_contract_messages() -> None:
    schema = json.loads((CONTRACTS_DIR / "ws-messages.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)

    valid_messages = [
        {"type": "session.start", "sample_rate": 16000},
        {"type": "session.interrupt", "reason": "user_barge_in"},
        {"type": "session.ping", "client_time_ms": 1000},
        {"type": "session.ready", "session_id": "00000000-0000-0000-0000-000000000001"},
        {"type": "session.pong", "client_time_ms": 1000},
        {"type": "session.pong"},
        {"type": "reply.start", "reply_id": "reply-1"},
        {"type": "reply.text_delta", "reply_id": "reply-1", "delta": "你好", "is_final": False},
        {"type": "reply.interrupted", "reply_id": "reply-1"},
        {"type": "reply.done", "reply_id": "reply-1", "audio_duration_ms": 1200},
        {"type": "error", "code": "CONSENT_NOT_VERIFIED", "message": "consent required"},
    ]
    for message in valid_messages:
        assert list(validator.iter_errors(message)) == [], message

    invalid_messages = [
        {"sample_rate": 16000},
        {"type": "session.start", "sample_rate": 8000},
        {"type": "reply.done", "reply_id": "reply-1"},
        {"type": "reply.text_delta", "reply_id": "reply-1", "delta": "x"},
        {"type": "session.pong", "client_time_ms": -1},
        {"type": "session.pong", "extra": True},
    ]
    for message in invalid_messages:
        assert list(validator.iter_errors(message)), message


def test_ws_binary_header_test_vector() -> None:
    header = struct.pack(">B3xQ", 0x02, 1234567890)
    assert len(header) == 12
    assert header.hex() == "0200000000000000499602d2"
    assert struct.unpack(">B3xQ", header) == (0x02, 1234567890)
