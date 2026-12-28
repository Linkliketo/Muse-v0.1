# MUSE-M3-04 审查与 E2E 准备清单（实时流式 voice_direct）

- 日期：2026-12-28
- 任务：`docs/tasks/M3-04-pr.md`（M3 门禁）
- 依据：`contracts/ws-protocol.md` / `ws-messages.schema.json`（v0.1.0 冻结）、`contracts/internal-model-api.md`（§5 M3 内部流：先草案预审 → captain 批准冻结 v0.3-M3 → 才实现）、`docs/tasks/M3-01-back.md` / `M3-03-model.md` / `M3-02-front.md`、`docs/design/soft-emboss-design.md` §6–§12。
- 状态：已接单，等待 back/model/front 提交 M3 交付（契约草案先做预审）；结论写 `reviews/M3-review.md`。

## 1. 内部契约 §5 v0.3-M3 预审（先于实现）

- [ ] `WS /v1/sessions/{worker_session_id}/stream` 草案：帧格式引用/对齐公开 `ws-protocol.md`（12 字节大端头、0x01 上行 PCM、0x02 下行 PCM、0x03 下行 JPEG、timestamp_ms 相对会话开始）；JSON 事件与字段（`reply.start`/`reply.text_delta`/`reply.interrupted`/`reply.done`/`error`；内部可能需 `turn.end`/静音检测规则）。
- [ ] 回合边界明确：公开协议无显式 turn-end，bridge 侧 VAD/静音≥阈值（如 700ms）或内部事件（仅内部，不改公开契约）；定义音频/帧下发节奏（20ms=640B 或 40ms 对齐 640 采样/帧@25fps）、首包/总时长、max_concurrency=1、QUEUE_BUSY 语义。
- [ ] 打断：`session.interrupt` → 停止当前生成/下发、清队列、回 `reply.interrupted{reply_id}`；断开清理（DELETE/关闭 WS、清理临时文件/锁/缓存）。
- [ ] 草案经 Muse-back 与 Muse-model 字段确认、capatin 批准记录，CHANGELOG 记录 `v0.3-M3` 冻结；冻结后变更须审批。

## 2. 后端 WS 审查（M3-01）

- [ ] 端点 `GET /ws/v1/sessions/{session_id}?token=<access_token>`：JWT 校验签名/过期/type=access；缺失/非法/过期 token 拒绝；会话必须存在且属于当前用户；非所有者/不存在关闭码 **4403**（不泄露存在性）；`delivery_type` 兼容（realtime_stream）。
- [ ] `session.start`（`sample_rate=16000`，`persona_profile_id` 可缺省沿用）后才允许 0x01；首条非 `session.start`/超时/非法 JSON/非法帧头关闭码与契约一致（4400 等）；`session.ready{session_id}` 在 bridge WS 建立后发送。
- [ ] 双向转发逐字节一致：客户端 12 字节头二进制 0x01 → bridge WS 0x01（或约定内部帧）；bridge 0x02/0x03 → 客户端**原样保留 12 字节头与 timestamp_ms**；bridge JSON `reply.start/text_delta/interrupted/done/error` 转发；`session.ping` → 后端回 `session.pong{client_time_ms}`（本地回显）；`session.interrupt{reason?}` → 透传 bridge 并标记。
- [ ] 只读字幕：`reply.text_delta` 仅转发/可选审计，不进入生成链路，不写敏感内容到日志。
- [ ] 资源释放：客户端断开/正常关闭/异常/取消 → 关闭 bridge WS、调用 bridge `DELETE /v1/sessions/{worker_session_id}`（best-effort，不抛挂）、释放会话映射/任务；bridge down/连接超时/首条超时 → 发 `error{MODEL_UNAVAILABLE}` 后优雅关闭（不挂死、不 500、不无限等）；开启/关闭时检查任务取消与 await 清理。
- [ ] 权限/配额：复用会话创建时权限（登录、底档归属/授权、模型在线/引擎、通行票/配额、delivery/realtime 支持）；流式结束按 `reply.done` 结算 1 轮 + `audio_duration_ms`（秒向上取整）写入 `quota_usage_daily`；失败/打断不扣或按契约说明；并发请求配额/槽位原子性。
- [ ] 异步/背压/超时：无同步阻塞（DB/文件/httpx 用 async 或 to_thread）；WS 发送背压/队列上限（慢客户端丢弃策略或限流）；bridge 读写超时、心跳/空闲超时；异常关闭 code 完整（1000/1011/4403 等）；日志不泄露 token/内部地址/堆栈。
- [ ] 内部契约对齐：bridge 路径/字段/错误码与冻结 `v0.3-M3` 一致；bridge 内部地址仅后端配置、不返给前端；`MODEL_ASR_BASE_URL`/`MODEL_BRIDGE_BASE_URL` 分离保持。
- [ ] 测试：backend pytest（fake/Stub bridge WS）覆盖正常 1 轮、打断、4403、无效 token、bridge down、关闭清理 DELETE、ping/pong、配额结算/不扣、二进制帧透传字节一致；既有 146+ 测试回归通过。

## 3. Bridge WS 审查（M3-03）

- [ ] §5 WS 端点与冻结内部契约一致；帧/JSON 对齐公开协议（12 字节大端头、0x01/0x02/0x03、事件字段）。
- [ ] 音频：接收 16k mono s16le 20ms 帧；VAD/静音判停；回复 TTS 重采样 16k（resample_poly）；0x02 按 20ms/40ms 分块并正确 timestamp_ms；0x03 JPEG 512×512@25fps，每帧 640 采样，帧数 ≈ 25×时长（±合理容差）；可见 AI 生成水印。
- [ ] 文本：`reply.start` → `reply.text_delta`（只读旁路，带 reply_id/is_final）→ `reply.done{audio_duration_ms}`；无中间文字接缝主链路（不得外部接 ASR/TTS/文字回灌 ④）。
- [ ] 打断：`session.interrupt` 后停止生成/下发、清队列、回 `reply.interrupted{reply_id}`；端到端 ≤1 秒（从发送 interrupt 到停止新帧/收到 interrupted 确认），不泄漏旧 reply_id 后续帧。
- [ ] 资源：断开清理会话临时目录/缓存/锁（op_lock 释放）、omni/FlashHead 上下文释放；并发 max_concurrency=1 时新会话/请求返回 QUEUE_BUSY；bridge 未 ready 503。
- [ ] 实测：node-3 真机 WS 会话端到端至少 1 轮（推 PCM → reply.start/0x02/0x03/reply.done），记录首包延迟、总时长、帧数/帧率、显存；打断实测；不在仓库记录连接信息/私钥。

## 4. 前端 WS/播放审查（M3-02）

- [ ] WS URL 同源相对（`/ws/v1/sessions/{id}?token=`），不硬编码 host，不直连 18090/18091/18092；`/studio/:series` 路由与 M6 平台化保持，Muse 默认 realtime_stream，turn_mp4 保留为弱网/降级备用。
- [ ] 采集：`getUserMedia`（echoCancellation/noiseSuppression/autoGainControl）；AudioContext 采集/重采样到 16k mono s16le 每 20ms=640B（或等价合法 20ms 块）；12 字节大端头 `0x01` + `timestamp_ms` 相对会话开始；仅说话/开关控制或持续推流；停止/离开释放麦克风 track 与 AudioContext。
- [ ] 协议：`decodeBinaryFrame` 严格 12 字节头（`getUint8(0)`、`getBigUint64(4,false)`、偏移 12 payload、保留字节校验/容错）；`0x02` 16k pcm_s16le → Web Audio 播放；`0x03` JPEG → `createImageBitmap` 绘制 `<canvas>`；`reply.text_delta` 只读字幕可开关；`reply.start` 清空上一轮未播队列/平滑切气泡；`reply.interrupted` 立即清空音频 buffer+帧队列并停止；`reply.done` 回空闲；`error MODEL_UNAVAILABLE` 等本地化+优雅回退；`session.ping/pong` 心跳。
- [ ] 同步：以音频 `timestamp_ms`/播放时钟为主时钟调度 0x02 与 0x03（每帧 640 采样/40ms 对齐）；帧队列丢弃过期帧/超时帧避免越播越偏；连续多轮无累积漂移；打断后旧帧旧音频不得继续播放。
- [ ] 资源/卸载：组件卸载/路由切换/关闭页面关闭 WS（清理定时器、心跳、AudioContext、麦克风 tracks、ImageBitmap close）；不因 StrictMode 双挂载创建双连接/双麦克风。
- [ ] UI/设计：实时状态（连接中/就绪/聆听/思考/播放中/已打断/模型待接入）；保留 AI 生成角标、非商业声明、下载控制、§6–§12（平面容器/浮雕两态/§11 hover 仅亮度/§12 对称全包阴影/淡彩/对比度/390×844 触控 ≥44px）。
- [ ] 测试：vitest 覆盖帧编解码/640 采样对齐/音频时钟调度/过期帧丢弃/打断清队列/心跳/cleanup；Playwright 冒烟（假 WS 或真后端+假麦克风）连上→reply.start+0x02+0x03→canvas 绘制→打断发 session.interrupt 停止→error 降级；`npm run build` + clean build 无 mock/无硬编码；390×844 浅/深截图与设计回归。

## 5. `tests/e2e/` M3 实时流测试计划

- `tests/e2e/test_m3_ws_protocol.py`（真实后端 + 隧道 bridge；若 bridge 未就绪则按约定 skip，bridge 就绪时强断言）：
  - WS 鉴权：无 token/非法 token/过期 token → 握手拒绝/close（4401/4403 按契约）；用户 B 用用户 A 的 `session_id` → close **4403**；会话不存在 → 4403。
  - 首条消息：非法 JSON/非 session.start → close 4400 或契约 code；`session.start{sample_rate:16000}` → 收到 `session.ready{session_id}`。
  - 二进制帧头：客户端发 12 字节大端头 0x01（payload 640B 或合法 chunk）→ 服务端/后续 0x02/0x03 帧按 12 字节头解析，校验 `frame_type`/保留字节 0/`timestamp_ms` big-endian/payload 偏移 12。
  - 完整一轮（真实或 stub bridge）：推上行 PCM（或按内部静音判停规则发足够静音）→ 收到 `reply.start{reply_id}` → `reply.text_delta`（只读，字段/reply_id/is_final）→ 0x02 音频帧（16k mono s16le，帧长 20ms/640B 或约定）→ 0x03 JPEG 帧（512×512，帧数≈25fps×audio_duration，timestamp 对齐）→ `reply.done{reply_id,audio_duration_ms}`；校验帧数/时长/音频字节数比例与首包/总时长记录。
  - 打断：回复中途发 `session.interrupt{reason:"user_barge_in"}` → 收到 `reply.interrupted{reply_id}`；之后不再收到该 reply 的 0x02/0x03/text_delta 帧（或旧帧到达时间 <1s 停止）；测量打断→停止延迟 ≤1s。
  - 心跳：`session.ping{client_time_ms}` → `session.pong{client_time_ms}`（回显一致）。
  - 关闭清理：客户端主动 close → 后端关闭 bridge WS 并调用 bridge DELETE 清理 worker 会话（通过 stub bridge 记录/或后端日志/再连同一 worker 不可用验证）；后台任务无残留。
  - bridge down/超时：将 bridge 指向不可达端口（需独立测试后端实例/env）或 stub bridge 断开 → 客户端收到 `error{code:"MODEL_UNAVAILABLE"}` 后优雅关闭，不挂死、不 500、不无限等待。
  - 配额结算：完成一轮 `reply.done` 后 `/account/summary.usage_today.turns_used` +1、video_seconds 增加 ceil(duration_ms/1000)；失败/打断不扣；重复 done 不重复扣（幂等/CAS）。
  - 只读字幕：`reply.text_delta` 仅作为事件转发（无外部 TTS/ASR 交互）；bridge 内部错误不泄露内部地址/堆栈给浏览器。
- 真实桥接 e2e 若 18092 当前 ready：按 M3 报告参数推合成/真实 16k PCM（如 SAPI 中文问题音频），完成至少 1 轮并记录延迟/帧率/帧数；如 bridge 未就绪：记录 skip 原因，使用 backend/tests 的 fake bridge WS 结果 + 待 captain 协调真机复测。
- 报告 `reviews/M3-review.md`：APPROVE/REQUEST_CHANGES（文件+行号+原因+修改要求）；仅提交 `reviews/`、`tests/e2e/`。

## 6. 执行步骤

1. 契约预审（§5 v0.3-M3 草案）→ 回报 captain。
2. 各作者 `[DONE]` 后：git scope/密钥扫描 → 独立 backend pytest / model 报告复核 / frontend tsc+vitest+build+clean build → 写并运行 `tests/e2e/test_m3_ws_protocol.py`（stub/真实 bridge）→ 静态/设计回归检查 → 输出 `reviews/M3-review.md` 并 herdr 回报。
