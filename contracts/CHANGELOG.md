# Contracts Changelog

All changes to `contracts/` after freeze require prior approval from Muse-captain via herdr.

## v0.1.0-draft — 2026-12-27

- Initial draft by Muse-back for MUSE-M0-01 (pending Muse-captain approval and Muse-PR consistency check).
- Added `contracts/openapi.yaml` (OpenAPI 3.1):
  - REST prefix `/api/v1`, unified envelope `{code, message, data, trace_id}`.
  - Endpoints: `GET /health`, `GET /models`, `POST /auth/register|login|refresh`, `GET /me`, `GET/POST /persona-profiles`, `GET/DELETE /persona-profiles/{id}`, `POST /persona-profiles/{id}/voice-consent/start|verify`, `POST /sessions`, `POST /sessions/{id}/turn-mp4`, `GET /media/{asset_id}/play`, `GET /admin/models`, `PATCH /admin/models/{id}`.
  - Enums: `interaction_mode` = `voice_direct` (P0) / `cascade` (reserved, rejected with `MODEL_UNSUPPORTED_MODE`); `delivery_type` = `realtime_stream` / `turn_mp4`; `access_type` = `free` / `pass_required`; model `status` = `draft/internal/canary/trial/released/maintenance/archived`.
  - Error codes use domain prefixes (`AUTH_`, `CONSENT_`, `MODEL_`, `PASS_`, `ENTITLEMENT_`, `QUEUE_`, `QUOTA_`, `FILE_`, plus generic envelope codes).
  - Naming follows PRD Ch15: booleans `is_*`, timestamps `*_at`, durations `_ms`/`_seconds`/`_hours`, enum columns `*_type`.
  - No CTEG / 53-dim FLAME fields (superseded by model coverage doc).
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
- Pending captain decision: removal/annotation of legacy `output_video_mode` (`3d_render`/`both`) and `render_mode` (`param_stream`) enum values.
