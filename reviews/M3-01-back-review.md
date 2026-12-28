# REVIEW — MUSE-M3-01（Muse-back：公开实时 WS + bridge 内部流转发）

- 结论：**REQUEST_CHANGES（2 项 P1 必改；其余项通过，附 4 条 P2 建议）**
- 审查范围：`53e9a7f`（契约 v0.3-M3 冻结）+ `9578828`（实现，`backend/`），报告 `backend/reports/M3-back.md`
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 独立验证：`backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q` → **153 passed**（含 `tests/test_realtime_ws.py` 6 个处理器级集成测试 + `test_model_bridge.py` 扩展）；本地隧道 MySQL 当前未连通，未执行真实 API e2e（待隧道恢复/与 front + bridge 联调时执行 `tests/e2e/test_m3_ws_protocol.py`）。

## 1. P1 必改项

### P1-1 公开 WS 入口将内部 bridge 的 `error.message` 原样转发给浏览器（内部地址/异常细节泄露）

- 位置：`backend/app/api/v1/realtime_ws.py:320-328`（握手阶段 bridge `error`，`message` 直接 `text if isinstance(text, str) else ...`）；`:520-531`（运行期 bridge `error`，`message` 直接转发 `text if isinstance(text,str) else ...`）。
- 原因：内部 bridge 的 `error.message` 不保证是公开安全文案；Muse-model bridge 在 `run_reply` 失败时发送 `f"{type(exc).__name__}: {exc}"[:300]`（可能包含内部路径、omni HTTP 响应片段/上游错误文本），`omni_client` 的 `OmniError` 也带上游响应片段。M3-04 审查项要求"不泄露内部 bridge 地址/凭据/堆栈"；前端会将 `error.message` 展示/记录。虽然 `code` 已做 `_map_error_code`，但 `message` 未做白名单/通用化。测试仅断言 `code`，未覆盖 message 泄露。
- 修改要求：
  1. 对 bridge 转发的 `error`（握手与运行期两处）统一使用公开安全 message：按 `code` 映射固定文案（`VALIDATION_ERROR`→"invalid request"、`QUEUE_BUSY`→"model service is busy, please try again later"、`MODEL_UNAVAILABLE`/`NOT_FOUND`/其他→"model service unavailable" 等）；原始 bridge message 只写服务端警告日志（且日志不得含 token/凭据/用户音频/字幕全文）。
  2. 建议同时在 `gpu_workers/services/session_bridge/app.py` 的 WS 错误响应中改为通用 message（内部异常仅 `logger.exception`），防御纵深。
  3. 增补单测：fake bridge 推送含 `127.0.0.1:18092`/文件路径/`Traceback` 的 message，断言浏览器收到的 `error.message` 为通用文案、不含内部信息。

### P1-2 客户端 `0x01` 二进制帧上限写死 640B 并 close 1009，与冻结公开契约（上限 64 KiB）冲突

- 位置：`backend/app/api/v1/realtime_ws.py:32`（`MAX_UPLINK_PCM_BYTES = 640`）与 `:378-380`（`payload_len > MAX_UPLINK_PCM_BYTES` → `MessageTooBigError` → close `1009`）。
- 原因：冻结的 `contracts/ws-protocol.md` §2.2 明确：`0x01` 单帧负载上限 **64 KiB**，20ms=640B 仅为推荐值；后端对 642B 合法帧直接以 1009 断开，违反公开契约（`tests/test_realtime_ws.py` 甚至断言 642B→1009，固化了该不兼容）。Model bridge WS 已声明"支持任意分片，内部按 640B 分帧"（`gpu_workers/reports/M3-model.md`），后端无需限制 640B。
- 修改要求：将 `MAX_UPLINK_PCM_BYTES` 改为 `64 * 1024`（64 KiB）并原样转发至 bridge（bridge 负责按 640B 分帧）；保留 `0x01` 帧、保留字节 0、偶数 payload/非空校验；相应更新测试（642B 合法转发；>64KiB 才 1009）。若仍希望限制为 640B，需先经 captain 批准修改公开契约（不推荐，前端/其他客户端可能按 40ms=1280B 批量发送）。

## 2. 已核对通过项

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 鉴权/close 码 | PASS | 缺 token/非法 token/过期/用户不存在/disabled → close 4401；会话不存在或非所有者 → 4403（不泄露存在性）；`delivery_type!=realtime_stream` → `error MODEL_UNSUPPORTED_MODE` + 4400；`?token=` 校验含 type=access/过期 |
| 首条 `session.start` | PASS | 10s 超时 4400；非 JSON/非 `session.start`/`sample_rate!=16000`/`persona_profile_id` 不一致/首条二进制 → `error VALIDATION_ERROR` + 4400；文本 >16KiB → 1009；与 ws-protocol 一致 |
| bridge 握手 | PASS | `open_stream` 连接 `ws(s)://MODEL_BRIDGE_BASE_URL/v1/sessions/{worker}/stream`（trust_env=False、5s 连接、2s close、max_size 4MiB）；内部 `session.start` → 等 `session.ready`（15s，最多 64 帧）；bridge 不可用/超时/断开/QUEUE_BUSY → 浏览器 `error` + close 1011；成功发公开 `session.ready{session_id}` |
| 二进制转发 | PASS | 客户端 `0x01` 校验 12 字节头/保留字节/仅 0x01/偶数非空/ts≤24h 后原样转发；bridge `0x02/0x03` 仅转发且保留 12 字节头与 timestamp（`realtime_ws.py:441-448`） |
| JSON 过滤/事件 | PASS | `reply.start/text_delta/interrupted/done` 按公开字段重建（text_delta 只保留 `reply_id/delta/is_final`，丢弃内部字段且不记录字幕内容）；`error` 映射公开错误码（NOT_FOUND/未知→MODEL_UNAVAILABLE，QUEUE_BUSY/VALIDATION_ERROR/INTERNAL_ERROR 保留）；`session.ready/pong` 不重复转发；`session.ping` 本地回 `session.pong{client_time_ms}`（不转发）；重复 `session.start`/未知类型/非法 reason → VALIDATION_ERROR+4400 |
| 打断与终态 | PASS | 客户端 `session.interrupt` 记录当前 `reply_id` 为 interrupted 并透传 bridge；`reply.interrupted` 标记并清 current；`reply.done` 先到→转发+结算（`settled` 按 reply_id 去重），迟到 interrupted 不再扣；interrupt 先到→迟到 done 仍转发但不结算；重复 done 不重复扣（单测覆盖） |
| 配额结算 | PASS | `reply.done` 非中断结算 1 轮 + `ceil(audio_duration_ms/1000)`；`turn_service.increment_usage` 增加 `SELECT users ... FOR UPDATE` 用户行锁后查/建 `quota_usage_daily`（修复并发首次插入唯一键冲突/超扣），turn-mp4 共用；失败结算只 warning 不杀流 |
| 关闭清理 | PASS | `finally`：2s 内关闭 bridge stream、2s 内 best-effort `bridge.close_session`（HTTP DELETE）、3s 内更新 session `status=closed/closed_at`、最后关闭浏览器连接；清理步骤超时/异常不向上抛；客户端断开后 stream closed + DELETE 调用 + session closed 单测覆盖 |
| 内部契约对齐 | PASS | 内部握手/帧/事件/error close 4404/QUEUE_BUSY 等与 v0.3-M3 冻结契约一致（`53e9a7f` CHANGELOG 已记录）；公开契约未改 |
| 依赖/目录/安全 | PASS | `websockets==17.4` 显式加入 requirements；`9578828` 仅 `backend/`；无密钥/上传文件入库；日志不记录 token/字幕；bridge 内部地址不出现在公开 error.code/bridge URL 字段 |

## 3. P2 建议（不阻塞但建议修复）

1. **同会话重复连接/关闭影响（`realtime_ws.py:184-191,570-587`）**：未检查 `session.status`（closed 可重连）且未防止同一 session 两个并发 WS 连接；任一连接的 `finally` 会 `DELETE` 同一 `worker_session_id` 并标记会话 closed，可能打断另一活动连接。建议维护活动连接注册表（同一 session 已有连接时拒绝/关闭旧连接）并在连接前拒绝 `status=closed` 的会话。
2. **配额结算取消风险**：`_settle_usage` 在 `bridge_loop` 中 await；若客户端断开触发 `asyncio.wait` 取消 bridge_loop，正在结算的 DB 事务可能被取消（仅 warning 丢失扣减）。建议用 `asyncio.shield` 或独立任务并记录失败重试。
3. **token 查询串日志**：`?token=<access_token>` 可能被 uvicorn/nginx access log 记录；建议部署层脱敏 query 参数（与媒体 `?token=` 同类问题）。
4. **bridge error 防御纵深**：同时让 Muse-model bridge 错误响应返回通用 message（内部细节只写日志），后端公共映射作为第二道防线。

## 4. 后续

- 修复 P1-1、P1-2 并提交小 commit 后在 herdr 回报；我会复跑 `backend` 测试（含更新后的 realtime/mock 测试）并等待隧道恢复后补真实 WS e2e（`tests/e2e/test_m3_ws_protocol.py`）。Muse-model M3 审查见 `reviews/M3-03-model-review.md`；M3 最终结论待 front M3 交付后汇总 `reviews/M3-review.md`。

## 5. rev.2 复审（commit `56912f3`，2026-12-28）

- 结论：**APPROVE（2 项 P1 已修复并复测通过；M3-01 后端审查通过）**
- 独立验证：`backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q` → **154 passed**；`tests/test_realtime_ws.py` → **7 passed**。
- P1-1 修复核对：`realtime_ws.py` 新增 `PUBLIC_ERROR_MESSAGES` 与 `_public_error_message()`，握手（原 320-328）与运行期（原 520-531）bridge `error` 均映射为公开通用文案（`MODEL_UNAVAILABLE`/`QUEUE_BUSY`/`VALIDATION_ERROR` 等），原始 detail 仅 `logger.warning`（截断 300 字符，不含 token/字幕内容）；测试断言浏览器收到的 message 不含内部地址/`Traceback`/`secret` 等片段，覆盖握手与流中 error。日志中仍保留截断 detail 属服务端诊断用途，可接受（建议避免记录用户音频/字幕）。
- P1-2 修复核对：`MAX_UPLINK_PCM_BYTES = 64 * 1024`；`0x01` 载荷非空偶数 ≤64KiB 原样转发（bridge 内部按 640B 分帧），>64KiB 才 close 1009；保留字节 0/仅 0x01/timestamp≤24h 校验保留；测试更新（642B 原样转发不关闭；64KiB+2 → 1009 且未转发）。
- P2 顺手项已落实：`session.status == "closed"` 重连拒绝（VALIDATION_ERROR+4400）；同 session 活动连接注册表（`app.state.active_realtime_sessions`，第二并发 WS 拒绝 VALIDATION_ERROR+4400，finally 清理）；配额结算 `asyncio.create_task` + `asyncio.shield` 防断线取消；`contracts/CHANGELOG.md` 与 `internal-model-api.md` §5 说明同步（无字段/事件变更，记录本次 review fix；冻结后说明性澄清已随 captain 复核请求合入）。
- 遗留（不阻塞 M3-01 APPROVE）：
  1. 公开契约 `ws-protocol.md` 未改；后端 64KiB 已与冻结公开契约一致。
  2. 真实 WS 端到端 e2e（真实浏览器/后端 8000 + 18092 隧道）待本地 MySQL/Redis 隧道恢复及 front M3 交付后执行 `tests/e2e/test_m3_ws_protocol.py`（当前本地 13306/16381 未监听）；stub/处理器级 7 tests 覆盖鉴权/close 码/帧/打断/清理/配额/重复连接/closed/错误 message 脱敏。
  3. `token` query 日志脱敏（部署层）与 bridge 侧通用错误文案为 P2 防御纵深项，已在 M3-03 报告提示。

**M3-01 结论：APPROVE（rev.2）**；待 front M3 交付与真实端到端联调后出 `reviews/M3-review.md` 最终 M3 结论。
