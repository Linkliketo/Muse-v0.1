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

## internal-model-api v0.3-M3 — review fix (MUSE-M3-01, 2026-12-28)

Muse-PR M3 review REQUEST_CHANGES fixes / clarifications (no field or event changes):

- Uplink `0x01` single-frame payload limit aligned with public `ws-protocol.md`: accept non-empty even payload <= **64 KiB** (bridge splits into 640-byte VAD chunks internally); only >64 KiB closes `1009`. Reserved bytes must still be zero and timestamp_ms <= 24h (malformed closes `4400`).
- Bridge `error.message` is never forwarded verbatim to browsers: backend maps error codes to a public generic message table (`MODEL_UNAVAILABLE`/`QUEUE_BUSY`/`VALIDATION_ERROR`/...) and logs internal detail server-side only.
- Same session rejects a second concurrent active WS and rejects reconnects after `status=closed` (`error VALIDATION_ERROR` + close `4400`); quota settlement wrapped with `asyncio.shield` so a client disconnect cannot cancel a completed reply's settlement.

## internal-model-api v0.3-M3 — 2026-12-28 (FROZEN, MUSE-M3-01)

Muse-captain approved freezing the M3 internal streaming scope in `contracts/internal-model-api.md` §5 after Muse-PR pre-review APPROVE and Muse-model field confirmation:

- `WS /v1/sessions/{worker_session_id}/stream` frozen (v0.3-M3):
  - Handshake `session.start{sample_rate:16000}` -> `session.ready{session_id (backend sessions.id), worker_session_id?}`; ready timeout 15s.
  - 12-byte big-endian frames (`>B3xQ`): `0x01` uplink PCM / `0x02` downlink PCM 16k mono s16le 20ms=640B / `0x03` JPEG 512x512@25fps with AI watermark; `timestamp_ms` relative to `session.ready`, monotonic; backend forwards `0x02`/`0x03` unchanged.
  - Turn boundary: bridge VAD RMS ~350 int16, silence >=700ms after speech; optional internal-only `turn.end` (not used by backend); `0x01` during generation ignored.
  - Events: bridge `session.ready`, `session.pong`, `reply.start`, `reply.text_delta`, `reply.interrupted`, `reply.done`, `error`; backend `session.start`, `session.interrupt`, optional `session.ping`, optional `turn.end`. Backend answers browser `session.ping` locally.
  - QUEUE_BUSY unified with Muse-model: shared single `op_lock` with `turn-mp4`; busy -> HTTP `POST /v1/sessions` 503 `QUEUE_BUSY` or WS `error{QUEUE_BUSY}`; backend preserves/maps `QUEUE_BUSY` (handshake-stage error -> public `error` then close 1011).
  - Browser-side validation enforced by backend: uplink binary only `0x01`, reserved bytes zero, payload <=640 bytes and even length, timestamp_ms <= 24h; malformed -> close 4400, oversize -> close 1009; text frame >16KiB -> close 1009.
  - Interrupt: bridge immediately replies `reply.interrupted{reply_id}`, stops further `0x02/0x03` within 1s, flushes queues, sends no `reply.done` for that reply; terminal state is first-wins between `reply.interrupted` and `reply.done`; interrupted replies never settle quota.
  - Quota settlement: on non-interrupted `reply.done` only; idempotent per `reply_id` (duplicate done does not double-charge); quota usage update serialized per user (row lock) to avoid concurrent insert/update races.
  - Close: bridge cancels in-flight generation and releases audio queue/op_lock/temp files on WS close; backend closes stream then best-effort `DELETE /v1/sessions/{worker_session_id}`, marks session closed.
- Browser-facing `contracts/ws-protocol.md` / `ws-messages.schema.json` unchanged (v0.1.0).
- Any change after this freeze requires Muse-captain approval via herdr.

## internal-model-api v0.3-M3-draft — 2026-12-28 (MUSE-M3-01, pending approval)

Draft M3 streaming extension in `contracts/internal-model-api.md` §5:

- `WS /v1/sessions/{worker_session_id}/stream` (bridge internal realtime stream):
  - Handshake: backend sends `{"type":"session.start","sample_rate":16000}` (required first message); bridge replies `{"type":"session.ready","session_id":"<backend sessions.id>","worker_session_id":"<optional>"}` (ready timeout 15s, `REALTIME_READY_TIMEOUT_SECONDS`); non-`session.start` first message -> `error VALIDATION_ERROR`.
  - Frames identical to public `ws-protocol.md`: 12-byte big-endian header `struct '>B3xQ'`; `0x01` uplink user PCM / `0x02` downlink reply PCM / `0x03` downlink JPEG (512x512@25fps); backend forwards `0x02`/`0x03` byte-for-byte preserving headers/timestamps.
  - Turn boundary (internal only): bridge energy/VAD on `0x01` PCM, silence >= 700ms after speech ends the user turn; no browser turn-end message required.
  - Events: bridge -> backend `session.ready`, `session.pong`, `reply.start`, `reply.text_delta`, `reply.interrupted`, `reply.done`, `error`; backend -> bridge `session.start`, `session.interrupt`, optional `session.ping` (backend answers browser ping locally), optional internal-only `turn.end` (never exposed to browser).
  - VAD: RMS threshold ~350 int16, silence >=700ms after speech triggers a turn; `0x01` during generation is ignored (single concurrency, busy -> `error QUEUE_BUSY`); timing: `0x02`/`0x03` share reply audio clock `base_ms + samples/16`, 40ms tick interleaving 2x20ms PCM + 1 JPEG; `reply.done{audio_duration_ms}` at end.
  - Internal errors/close: unknown `worker_session_id` -> `error NOT_FOUND` then close 4404; not ready -> `error MODEL_UNAVAILABLE`.
  - Interrupt: bridge stops generation, flushes queues, replies `reply.interrupted{reply_id}`, and sends no further frames/`reply.done` for that reply.
  - Close: bridge cancels in-flight generation and releases audio queue/op_lock/temp files on WS close (metadata retained until DELETE); backend closes bridge WS then best-effort `DELETE /v1/sessions/{worker_session_id}`; backend settles quota on non-interrupted `reply.done` (1 turn + ceil(audio_duration_ms/1000) video seconds).
  - Bridge unavailable/handshake failure/timeout -> browser receives `error{MODEL_UNAVAILABLE}` then close `1011`.
- Browser-facing `contracts/ws-protocol.md` / `ws-messages.schema.json` unchanged; status **draft pending Muse-model confirmation + captain approval**.

## v0.4.0 — 2026-12-28 (FROZEN)

Muse-captain approved freezing the M6 multi-series routing extension at **v0.4.0** (decision `docs/decisions/M6-01-contract-freeze-v040.md`) after Muse-PR pre-review APPROVE (`reviews/M6-01-contract-preview.md`):

- `contracts/openapi.yaml` `info.version` = `0.4.0`; content as drafted in `337cbdf`.
- Confirmed implementation rules:
  - `POST /sessions` optional `model_version_id` (omitted/null defaults to non-mock Muse `voice_direct` model `muse-rivus`, backward compatible); `SessionCreated.model_version_id` echoes the selected model.
  - Check order: persona ownership -> interaction mode/validation -> persona voice-consent -> model lookup (404 `MODEL_NOT_FOUND`) -> online status (403 `MODEL_NOT_AVAILABLE`) -> mock/no-engine (503 `MODEL_UNAVAILABLE` with clear message, no session row, no bridge call, no quota deduction) -> entitlement/quota -> delivery compatibility -> bridge session creation.
  - **Canary policy (unified with `/models`)**: canary gray-routing rules are not implemented in this release; for non-admin users a canary model is not directly usable — `POST /sessions` returns 403 `MODEL_NOT_AVAILABLE`, and `GET /models` reports `can_use_now=false`, `required_action=coming_soon` (status remains visible as canary). Admin preview remains allowed (except archived).
  - `/models` returns accurate `series_slug`/`model_key` for all 5 series; `PUBLIC_WEB_BASE_URL` (server `.env` and default config) is `https://sentiluna.linkling.cn`, used for `invite_url`.
- WebSocket protocol unchanged; any change after this freeze requires Muse-captain approval via herdr.

## v0.4.0-draft — 2026-12-28 (MUSE-M6-02, pending captain approval)

Draft multi-series platform routing extension (additive; backward compatible):

- `openapi.yaml` version `0.4.0-draft`.
- `SessionCreateRequest` gains optional nullable `model_version_id` (UUID). When omitted/null the backend keeps v0.1 behavior and picks the default non-mock Muse `voice_direct` model (`muse-rivus`).
- `SessionCreated` gains required `model_version_id` echoing the selected model version.
- `POST /sessions` routing rules documented: unknown `model_version_id` -> 404 `MODEL_NOT_FOUND`; model not online (`draft`/`internal`/`canary`/`maintenance`/`archived` for non-admin; admin preview rules apply) -> 403 `MODEL_NOT_AVAILABLE`; model without an engine (`is_mock=true` or `adapter_type=mock`, currently all non-Muse series placeholders) -> 503 `MODEL_UNAVAILABLE` with a clear message (never 500). Entitlement/quota/consent/bridge checks remain in force for routable real-engine models.
- `/api/v1/models` already returns accurate `series_slug` / `model_key` for the 5 released series (`mirror-rivus`, `muse-rivus`, `mind-rivus`, `sense-rivus`, `world-rivus`); no schema change.
- `PUBLIC_WEB_BASE_URL` deployment value updated to `https://sentiluna.linkling.cn`; admin pass `invite_url` continues to be built from `PUBLIC_WEB_BASE_URL` (no code contract change).
- WebSocket protocol and all other endpoints unchanged; status: **draft pending Muse-captain approval + Muse-PR pre-review**.

## internal-model-api v0.2-M2 — 2026-12-28 (FROZEN, MUSE-M2-02)

Muse-captain approved freezing the M2 bridge scope in `contracts/internal-model-api.md` §4 after Muse-model field confirmation (draft commit `37a916c`):

- Frozen M2 bridge endpoints (`MODEL_BRIDGE_BASE_URL`, deployed tunnel `127.0.0.1:18092`):
  - `GET /health/ready` (200 `status=ready` / 503 loading)
  - `POST /v1/sessions` (multipart: `session_id` idempotent UUID, `persona_profile_id`, `locale`, `interaction_mode`, `portrait_file`, `ref_audio_file` -> `{session_id, worker_session_id, status:ready}`)
  - `POST /v1/sessions/{worker_session_id}/turn-mp4` (multipart: `audio_file`, optional `turn_id` -> JSON `{reply_text, audio_base64 (WAV 16k mono s16le), audio_mime_type, video_base64 (512x512@25fps H.264+AAC faststart MP4), video_mime_type, duration_ms, latency_ms?}`)
  - `DELETE /v1/sessions/{worker_session_id}` (best-effort cleanup)
  - Error body `{code,message}`: 400 `VALIDATION_ERROR` / 413 `FILE_TOO_LARGE` / 503 `MODEL_UNAVAILABLE`|`QUEUE_BUSY` / 500 `INTERNAL_ERROR`.
- Backend call defaults: `trust_env=False`, connect timeout 5s, session timeout 90s, turn timeout 180s (configurable up to 180-300s). `MODEL_ASR_BASE_URL` (18091) remains separate from `MODEL_BRIDGE_BASE_URL` (18092); M1 ASR contract unchanged.
- M3 streaming endpoints remain placeholders requiring separate approval. Browser-facing contracts (`openapi.yaml` v0.3.0, `ws-protocol.md`, `ws-messages.schema.json`) unchanged.

## v0.3.0 — 2026-12-27 (FROZEN)

Muse-captain approved freezing the M5 contract extension at **v0.3.0** (decision `docs/decisions/M5-02-contract-freeze-v030.md`) after Muse-PR consistency pre-review APPROVE (`reviews/M5-01-contract-preview.md`):

- `contracts/openapi.yaml` `info.version` = `0.3.0`; contents as drafted in `e550f36` plus `PassApplicationCreateRequest.requested_series` items restricted to enum `[mirror, muse, mind, sense, world]` (per pre-review §2.4; backend also validates/deduplicates in the application layer).
- Implementation requirements accepted from pre-review §2:
  1. `email-code` / `password-reset/request` anti-enumeration and SMTP-failure semantics are identical for existing and non-existing emails (always send the code; failure -> 503 `EMAIL_SEND_FAILED` for both).
  2. Verification codes are stored only as keyed HMAC-SHA256 hashes (server secret), never plaintext or bare SHA-256; Redis-C atomic one-time consumption and attempt counting, verification fails closed on Redis errors.
  3. Send limits 1/email/60s, 5/email/hour, per-IP hourly, with `Retry-After`; no code/credential in logs or HTTP responses.
  4. `requested_series` whitelist `mirror/muse/mind/sense/world` + dedupe.
  5. Approve transaction locks `pass_applications` then `passes`; SMTP send has a hard timeout <= 10s inside the transaction; on send failure the whole transaction rolls back (application pending, pass unused, no grant/audit rows) and returns 503 `EMAIL_SEND_FAILED`; `pass_grants.pass_id` has a DB unique constraint.
  6. Single pending application per user serialized via a user-row lock; duplicate returns 409 `PASS_APPLICATION_PENDING`.
  7. Password reset enforces the same password strength as registration (8-128 chars with letters and digits, Argon2) and revokes all `auth_sessions` refresh tokens.
- Pass plaintext needed for granting is stored encrypted at rest (Fernet, `PASS_ENCRYPTION_KEY` env or derived from JWT secret with warning) in `passes.pass_plain_encrypted` and `pass_grants.pass_plain_encrypted`; contract responses/lists never expose it except `AccountPassGrant.pass_plain` for account-mode unclaimed grants of the owner.
- WebSocket protocol unchanged (`ws-protocol.md`, `ws-messages.schema.json`).
- Any change after this freeze requires Muse-captain approval via herdr; implementation proceeds in `backend/` (MUSE-M5-01).

## v0.3.0-draft — 2026-12-27 (MUSE-M5-01, pending captain approval)

Draft contract extension for M5 (email verification codes, password reset, education pass applications + admin review/grant):

- `openapi.yaml` version `0.3.0-draft`; added tag `pass-applications`.
- Email verification codes / password reset:
  - `POST /api/v1/auth/email-code` (`{email, purpose: register|password_reset}`) sends a 4-digit code (1000-9999), stored only as a hash in Redis-C with 600s TTL, single-use, max 5 verification attempts; unified HTTP 200 response `{is_sent: true, expires_in_seconds: 600}` regardless of email existence; limits 1/email/60s, 5/email/hour, plus per-IP; 503 `EMAIL_SEND_FAILED` on delivery failure; 429 `AUTH_RATE_LIMITED`.
  - `POST /api/v1/auth/password-reset/request` (`{email}`) -> unified 200, same limits/TTL; `POST /api/v1/auth/password-reset/confirm` (`{email, code, new_password}`) -> 200 `{is_reset: true}`, revokes all refresh sessions; errors 400 `AUTH_CODE_INVALID` / `AUTH_CODE_EXPIRED`.
  - **Breaking change:** `POST /api/v1/auth/register` now requires 4-digit `email_code` (pattern `^[0-9]{4}$`) in addition to `email`/`password`; invalid/expired code -> 400 `AUTH_CODE_INVALID` / `AUTH_CODE_EXPIRED`. Existing clients/tests must request a code first.
  - New schemas: `EmailCodePurpose`, `EmailCodeRequest`, `EmailCodeSentResponse`, `PasswordResetRequest`, `PasswordResetConfirmRequest`, `PasswordResetResult`.
- Pass applications (education qualification):
  - `POST /api/v1/pass-applications` (logged-in) with `contact_email`, `real_name`, `organization`, `department`, `identity_type` (`student|teacher|researcher|other`), `education_info` (<=1000), `reason` (<=1000), optional `requested_series` (<=5 slugs) -> 201 `PassApplication` (`status=pending`); one pending application per user (duplicate -> 409 `PASS_APPLICATION_PENDING`).
  - `GET /api/v1/pass-applications/me` -> own applications with status/review notes (newest first).
  - Admin only: `GET /api/v1/admin/pass-applications?status=pending|approved|rejected` returns `PassApplicationAdmin` (includes `user_email`); `POST /api/v1/admin/pass-applications/{id}/approve` body `{pass_id, delivery_mode: email|account, note?}`; `POST /api/v1/admin/pass-applications/{id}/reject` body `{reason}` (required, 1-1000).
  - Approve semantics: single transaction with fixed lock order (application row then pass row); application must be pending (409 `PASS_APPLICATION_NOT_PENDING`); pass must be currently unused, unexpired and never granted (409 `PASS_GRANT_UNAVAILABLE`; DB unique on `pass_grants.pass_id`); pass plaintext encrypted at rest (Fernet key from env `PASS_ENCRYPTION_KEY`, never plaintext in DB); `delivery_mode=email` sends plaintext to `contact_email` before commit and rolls back on delivery failure returning 503 `EMAIL_SEND_FAILED`; `delivery_mode=account` sends no email and reveals plaintext only to the applicant in `/account/pass-grants` while `unclaimed`; approve never returns plaintext; writes `audit_logs`.
  - `GET /api/v1/account/pass-grants` -> own `AccountPassGrant` list (`pass_plain` non-null only for account-mode unclaimed grants); `AccountSummary` now also requires `granted_passes` array of `AccountPassGrant`.
  - New schemas: `PassApplicationIdentityType`, `PassApplicationStatus`, `DeliveryMode`, `PassApplicationCreateRequest`, `PassApplication`, `PassApplicationAdmin`, `PassApplicationList`, `AdminPassApplicationList`, `PassApplicationApproveRequest`, `PassApplicationRejectRequest`, `PassGrantStatus`, `PassGrant`, `AccountPassGrant`, `PassGrantList`.
- Error codes added to `ErrorResponse.code`: `AUTH_CODE_INVALID`, `AUTH_CODE_EXPIRED`, `EMAIL_SEND_FAILED`, `PASS_APPLICATION_PENDING`, `PASS_APPLICATION_NOT_PENDING`, `PASS_GRANT_UNAVAILABLE`.
- Email configuration: backend reads `EMAIL_SENDER` (`smtp|stub`), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_SSL`, `SMTP_USERNAME`, `SMTP_AUTH_CODE`, `SMTP_FROM`, `SMTP_FROM_NAME` from environment/.env only; secret values are never committed, documented or returned in responses; tests use `EMAIL_SENDER=stub` and logs never include verification code plaintext or SMTP credentials.
- WebSocket protocol unchanged (`ws-protocol.md`, `ws-messages.schema.json`).
- Status: **draft pending Muse-captain approval + Muse-PR consistency pre-review**; implementation starts only after freeze to version `0.3.0`.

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
