# Contracts Changelog

## v0.1.0 — 2026-12-27 (internal model API M1 scope frozen, MUSE-M1-01)

Approved by Muse-captain via herdr:

- Added `contracts/internal-model-api.md` and froze its M1 scope (**v0.1-M1**) for backend -> model bridge (127.0.0.1:18091):
  - `GET /health/ready` (503 loading / 200 ready with `status/service/ready/asr_backend/asr_model/asr_version/device/compute_type`).
  - `POST /v1/verify-consent` (multipart `audio` + `challenge_text` [+ optional `language`,`threshold`] or JSON `audio_base64`; 200 with `transcript/similarity/matched/challenge_text/threshold/digits_expected/digits_found/model/language/duration_ms/latency_ms`; errors `{code,message}` 400 `VALIDATION_ERROR` / 413 `FILE_TOO_LARGE` / 503 `MODEL_UNAVAILABLE` / 500 `INTERNAL_ERROR`).
  - Confirmed aligned with Muse-model implementation (commit 6153442).
- §4 M2/M3 placeholders (`POST /v1/sessions`, `WS /v1/sessions/{worker_session_id}/stream`, `POST /v1/sessions/{worker_session_id}/interrupt`) remain draft and require separate approval before M2/M3.
- No change to frozen browser-facing contracts (`openapi.yaml`, `ws-protocol.md`, `ws-messages.schema.json`); contract stays **v0.1.0**.
- Follow-up (voice consent): random 4-digit code is generated in 1000-9999 (no leading zeros) so ASR cannot drop leading zeros; backend code + tests synchronized.

All changes to `contracts/` after freeze require prior approval from Muse-captain via herdr.

## v0.2.0 — 2026-12-27 (FROZEN)

Muse-captain approved freezing the M4 contract extension at **v0.2.0** (decision `docs/decisions/M4-02-contract-freeze-v020.md`) after Muse-PR consistency pre-review APPROVE (`reviews/M4-01-contract-preview.md`, commit a8601d0):

- `contracts/openapi.yaml` `info.version` = `0.2.0`; contents as drafted in `a9853cd` plus `QuotaConfig` now explicitly requires `[daily_turns, daily_video_seconds, max_concurrency]` (per pre-review §2.2, aligned with backend `validation.py`).
- Implementation constraints accepted from pre-review §2: new required `is_ai_generated`/`non_commercial_notice` fields must be included in all ModelSummary/SessionCreated/TurnMp4Response responses; pass preview must not leak draft/internal model names; unauthenticated `/passes/*` returns 401 `PASS_LOGIN_REQUIRED`; `PATCH /admin/models/{id}` with only `reason` returns 400 `VALIDATION_ERROR` (no empty audit entry); `POST /sessions` switches pass_required rejection to 403 `PASS_REQUIRED` (and `ENTITLEMENT_EXPIRED` when only expired covering entitlements exist), old M1 tests updated.
- WebSocket protocol remains unchanged (`ws-protocol.md`, `ws-messages.schema.json`).
- Any change after this freeze requires Muse-captain approval via herdr; implementation proceeds in `backend/` (MUSE-M4-01).

## v0.2.0-draft — 2026-12-27 (MUSE-M4-01, pending captain approval)

Draft contract extension for M4 web-completeness (additive; no existing REST path or WS field removed/changed):

- `openapi.yaml` version `0.2.0-draft`; added tags `passes`, `account`, `series`.
- Passes (PRD Ch8):
  - `POST /api/v1/passes/preview` (logged-in only, minimal confirmation fields: ticket type, applicable models, duration, daily quota; no batch/notes/counts/other users; missing login -> 401 `PASS_LOGIN_REQUIRED`; errors `PASS_NOT_FOUND`/`PASS_ALREADY_REDEEMED`/`PASS_EXPIRED`/`PASS_EXHAUSTED`/`PASS_REVOKED`).
  - `POST /api/v1/passes/redeem` (header `Idempotency-Key` required; atomic lock order, dual unique constraints, entitlement snapshot; idempotent replay returns `is_replayed=true`).
  - Schemas: `PassTicketType`, `PassScopeType`, `PassStatus`, `EntitlementStatus`, `PassPlainRequest`, `PassApplicableModel`, `PassPreview`, `EntitlementSummary`, `RedeemResult`.
- Account: `GET /api/v1/account/summary` -> `AccountSummary` (`user`, `role`, independent `entitlements` cards with computed active/expired/revoked status, `usage_today`, `models` reachability).
- Series: `POST /api/v1/series/{slug}/subscribe` (public, idempotent, body `email` + `locale`) -> `SeriesSubscribeResponse`.
- Admin:
  - Added `GET /api/v1/admin/models/{id}` (alongside existing `GET /api/v1/admin/models` and `PATCH /api/v1/admin/models/{id}`); `AdminModelPatchRequest` gains optional `reason` for `audit_logs`.
  - `POST /api/v1/admin/passes` generates `pass_batches` + passes (plaintext `pass_plain`/`invite_url` returned only once; tide pass `duration_hours` required 1..8760 in application layer; defaults per PRD; writes `audit_logs`).
  - `GET /api/v1/admin/passes` (masked only, filters/pagination) and `GET /api/v1/admin/passes/batches`.
  - Schemas: `PassBatchCreateRequest`, `PassBatch`, `PassCreated`, `AdminPassGenerationResponse`, `PassListItem`, `PassListResponse`, `PassBatchListResponse`.
- `POST /api/v1/sessions`: description documents full `canAccess` rules (free vs `pass_required`, tide pass unlimited, swell selection by highest daily-turn quota then earliest expiry, no stacking, scope coverage, expired -> `ENTITLEMENT_EXPIRED`, missing -> `PASS_REQUIRED`, daily quota -> `QUOTA_EXCEEDED`, unrestricted never bypasses status gates).
- AI labeling / non-commercial:
  - Added required fields `is_ai_generated` (const true) and `non_commercial_notice` to `ModelSummary`, `SessionCreated`, `TurnMp4Response`.
  - No payment/recharge endpoints; non-commercial research preview only.
- WebSocket protocol unchanged (`ws-protocol.md`, `ws-messages.schema.json` stay as frozen).
- Status: **draft pending Muse-captain approval + Muse-PR consistency check**; implementation to start only after freeze (version bump to `0.2.0`).

## v0.1.0 — 2026-12-27 (non-breaking doc update, MUSE-M0-CONTRACT-02)

Approved by Muse-captain via herdr (server verified as MySQL 5.7.44, not 8.0):

- `contracts/openapi.yaml` `info.description` and `GET /api/v1/health` description updated from `MySQL 8` to `MySQL 5.7+`.
- Backend docs (`backend/README.md`) updated to `MySQL 5.7+` (server measured 5.7.44), documenting that MySQL 5.7 parses but does not enforce `CHECK` constraints, so M1 migrations must enforce enums/ranges/cross-field rules in the application layer while keeping explicitly named `ck_`/`pk_`/`fk_`/`uk_`/`idx_` constraints.
- No REST path, method, field, status code, error code, WebSocket protocol or enum changed; contract stays **v0.1.0**.
- Also note MUSE-M0-01 bug fix: `backend/app/resources.py` no longer passes PyMySQL-only `read_timeout`/`write_timeout` to `aiomysql.connect` (only `connect_timeout` + `charset=utf8mb4`), covered by `backend/tests/test_resources.py`.

## v0.1.0 — 2026-12-27 (non-breaking doc update, MUSE-M0-CONTRACT-01)

Approved by Muse-captain via herdr (user instruction: replace PostgreSQL with MySQL 8):

- `contracts/openapi.yaml` `info.description` and `GET /api/v1/health` description now document **MySQL 8** (default port 3306, SQLAlchemy 2.0 async + `aiomysql`) instead of PostgreSQL.
- No REST path, method, request/response field, status code, error code, WebSocket path, frame format or JSON event is changed; contract stays **v0.1.0**.
- Backend aligned: `requirements.txt` replaces `asyncpg` with `aiomysql` (+ `cryptography` for MySQL 8 default authentication); default URL uses `mysql+aiomysql://.../muse?charset=utf8mb4`; health probe renamed to MySQL; Alembic config updated. Real connection info (host/account/password) still pending user input and is not committed.

## v0.1.0 — 2026-12-27 (FROZEN)

Captain freeze decision (MUSE-M0-01, Muse-captain):

- Contracts frozen at **v0.1.0** for M1-M4 implementation by Muse-back / Muse-front / Muse-model.
- P1-2 decision: remove legacy 3D / parameter-stream era enum values from `contracts/openapi.yaml`:
  - `ModelSummary.render_mode`: only `["video_mp4"]` (removed `param_stream`).
  - `ModelSummary.output_video_mode`: only `["2d_video", null]` (removed `3d_render`, `both`).
  - `ModelSummary.output_modalities`: only `["text", "audio", "video"]` (removed `avatar_params`).
- `ErrorResponse.code` generic envelope codes `VALIDATION_ERROR`, `INTERNAL_ERROR`, `RESOURCE_NOT_FOUND` documented as intentional exceptions; domain errors keep `AUTH_`/`CONSENT_`/`MODEL_`/`PASS_`/`ENTITLEMENT_`/`QUEUE_`/`QUOTA_`/`FILE_` prefixes (changed `QUOTA_EXCEEDED` remains a domain-prefixed code).
- P1-1 fix included: `session.pong` (10 text-frame message types) in `ws-protocol.md` and `ws-messages.schema.json`.
- M1 follow-up: internal model service contract (`127.0.0.1:18091`: `/health/ready`, `POST /v1/sessions`, `WS /v1/sessions/{worker_session_id}/stream`, `POST /v1/verify-consent`) to be written to `contracts/internal-model-api.md` jointly with Muse-model.
- Any change after this freeze requires prior Muse-captain approval via herdr.

## v0.1.0-draft — 2026-12-27

- Initial draft by Muse-back for MUSE-M0-01 (pending Muse-captain approval and Muse-PR consistency check).
- Added `contracts/openapi.yaml` (OpenAPI 3.1):
  - REST prefix `/api/v1`, unified envelope `{code, message, data, trace_id}`.
  - Endpoints: `GET /health`, `GET /models`, `POST /auth/register|login|refresh`, `GET /me`, `GET/POST /persona-profiles`, `GET/DELETE /persona-profiles/{id}`, `POST /persona-profiles/{id}/voice-consent/start|verify`, `POST /sessions`, `POST /sessions/{id}/turn-mp4`, `GET /media/{asset_id}/play`, `GET /admin/models`, `PATCH /admin/models/{id}`.
  - Enums: `interaction_mode` = `voice_direct` (P0) / `cascade` (reserved, rejected with `MODEL_UNSUPPORTED_MODE`); `delivery_type` = `realtime_stream` / `turn_mp4`; `access_type` = `free` / `pass_required`; model `status` = `draft/internal/canary/trial/released/maintenance/archived`.
  - Error codes use domain prefixes (`AUTH_`, `CONSENT_`, `MODEL_`, `PASS_`, `ENTITLEMENT_`, `QUEUE_`, `QUOTA_`, `FILE_`, plus generic envelope codes).
  - Naming follows PRD Ch15: booleans `is_*`, timestamps `*_at`, durations `_ms`/`_seconds`/`_hours`, enum columns `*_type`.
  - No legacy 3D-avatar fields (superseded by the model coverage document).
- Added `contracts/ws-protocol.md`:
  - WS `/ws/v1/sessions/{session_id}?token=<access_token>`; close codes 4401/4403/4400/1000/1009/1011.
  - Binary frames: 12-byte big-endian header `struct('>B3xQ')` (`0x01` uplink PCM, `0x02` downlink reply PCM, `0x03` downlink JPEG, 8-byte `timestamp_ms`).
  - JSON events: `session.start/session.interrupt/session.ping` and `session.ready/session.pong/reply.start/reply.text_delta/reply.interrupted/reply.done/error` (10 text-frame message types).
  - `session.pong` echoes the `client_time_ms` value from `session.ping` (server does not substitute its own clock).
  - Read-only caption semantics, interrupt passthrough, resource release on close, 512x512@25fps aligned to 640 samples/40ms.
- Added `contracts/ws-messages.schema.json` (JSON Schema 2020-12) covering all ten text-frame message types.
- `ErrorResponse.code` generic envelope codes `VALIDATION_ERROR`, `INTERNAL_ERROR`, `RESOURCE_NOT_FOUND` are intentional non-domain envelope exceptions; domain errors use `AUTH_`/`CONSENT_`/`MODEL_`/`PASS_`/`ENTITLEMENT_`/`QUEUE_`/`QUOTA_`/`FILE_` prefixes.

### v0.1.0-draft rev.2 — 2026-12-27 (MUSE-M0-01-contract-fix)

- P1-1 fix: added `session.pong` to `ws-messages.schema.json` (`oneOf` + `$defs.session_pong`, optional `client_time_ms` echo), `ws-protocol.md` §3.1/§3.2, and backend contract tests.
- Low-priority: documented `AdminModel.request_timeout_ms` sub-key millisecond units and `additionalProperties: false`.
- P1-2 decision recorded in v0.1.0 section below (legacy enum values removed by Muse-captain freeze decision).
