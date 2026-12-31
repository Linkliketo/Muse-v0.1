# REVIEW — MUSE-M8 实时流式优化最终审查（M8-01 / M8-02 / M8-03）

- 最终结论：**APPROVE（通过）**。M8-01（模型流式/缓存/清理 P1/P2 修复）、M8-02（后端非阻塞清理/延迟报告/e2e）、M8-03（前端 350ms jitter lead/打断在途帧忽略/测试）均通过；无 P1/P0 阻塞项；附 P2 后续建议。
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 覆盖提交：
  - M8-01 模型侧：`f4dc2bb` + 复审修复 `5e4361c`（`reviews/M8-01-model-review.md` §5 APPROVE）
  - M8-02 后端：`65f651e` + P2 修复 `65b13a0`（`reviews/M8-02-back-review.md` §4 APPROVE）
  - M8-03 前端：`07a5e43` + P2 测试 `f472b2b`（`reviews/M8-03-front-review.md` §4 APPROVE）
  - 关联前置：`edd12c0`（OPS-01 ASR 端口解耦，`reviews/OPS-01-review.md` APPROVE）

## 1. 独立验证证据

| 验证项 | 结果 |
| --- | --- |
| 模型侧单测 | `gpu_workers/tests` → **23 passed**（含 `test_wav_stream.py` 5 项：wav_0..12 数字序、缺号等待、新 round 选择、空/流式头/截断拒绝） |
| 后端 WS 测试 | `backend/tests/test_realtime_ws.py` → **7 passed**（全量 154 passed 为报告数据） |
| 前端 | `tsc --noEmit` 零报错；`vitest` **15 files / 61 tests passed**；`npm run build` 通过 |
| 语法/部署探测 | `py_compile`（bridge/app/wav_stream/flashhead_engine）通过；`http://127.0.0.1:18092/health/ready` 返回 `ready=true`、`service_version=0.4.0` |
| 范围/安全 | 各提交均限定各自目录（模型 `gpu_workers/`、后端 `backend/`、前端 `frontend/`），无 contracts 字段变更、无密钥/连接信息入库；M8 报告与 M8-02 报告已脱敏短 ID/路径 |

## 2. M8 分项结论

### 2.1 M8-01 模型侧（APPROVE rev.2）
- **流式与性能**：create 缓存（肖像 latent 按 `persona+portrait hash`、omni 后台 init、同 persona context 复用）+ 逐 slice 24 帧流式（生成/水印/JPEG/40ms tick 发送并行）；报告 node-3 实测 create 0.09–0.23s、首帧 after reply.start 0.76–1.04s、9.6s 音频约 10.6s、underruns=0、打断 5.8ms/0 后续帧、turn-mp4 200。
- **P1-1 WAV 排序已关闭**：`wav_stream.py` 数字序号 + 当前 round + 连续 expected_idx + canonical header/完整 flush 校验；`app.py` 改用 `WavStreamReader`；`m8_stream_bench.py` 增加下行 0x02 与当前 round WAV 数字序重采样的逐字节比对及 `text_final`/非空断言；报告 paced 2 turns 14/13 个 WAV、`audio_order_match=true`、`rc=0`。
- **P1-2 断线清理已关闭**：`run_reply.finally` cancel 后循环 join producer 至真正结束（≤30s）再释放 `op_lock`；`stream_ws.finally` 等 run_reply 任务（≤25s）后再 rmtree，超时走 deferred cleanup，消除正常路径的 `rmtree` 竞态；报告实测断线后临时目录 1311ms 清理、同 session 重连 12.3ms 收到 `reply.start` 无 `QUEUE_BUSY`。
- **P2 已处理**：`encode_run` 异常→error 事件；`reply.start` VAD 触发即发（先 op_lock+发送，再异步等后台 init）；portrait cache `OrderedDict` LRU 上限 16；`jpeg_pool` lifespan shutdown；`SERVICE_VERSION=0.4.0`；bench text_final。
- 残留 P2：30s/25s 极端超时下仍可能先释放锁/deferred cleanup 面对存活 producer（正常路径已修复）；cancel 分支 decode 线程未完整 join；首轮等待 init 时持 op_lock 可能令并发 create 短暂 QUEUE_BUSY；flag 与最后 wav flush 可加短宽限。

### 2.2 M8-02 后端（APPROVE rev.2）
- WS 非阻塞清理：`finally` 同步解除 active、写 tombstone、调度后台 cleanup（stream.close≤2s / bridge DELETE≤2s / DB closed≤3s）后立即返回；重连同时查 DB `status=closed` 与 tombstone，返回 `VALIDATION_ERROR` + 4400；转发路径无额外缓冲/等待。
- P2 修复：`_mark_session_closed` 返回 bool，DB 失败时保留 tombstone 防重连窗口；清理失败 warning；lifespan drain `realtime_cleanup_tasks`；e2e 增加 `text_final` 等校验；报告脱敏（无 `4584df7d`）。
- 报告证据：服务器直连 18100 两次 + 公网 wss 一次 PASS（create 0.306–0.742s、首帧 after reply.start 1.70–1.77s、帧异常 0、打断直连 55.7–93ms / 公网 617.6ms、0 后续帧、usage 正确），并明确隧道/Cloudflare 固定开销与 max 417ms 突发统计。
- 残留 P2：公网 e2e 尚未逐字节校验音频顺序（M8-01 bench 已覆盖）；隧道稳定性仍是部署最高风险（keep_tunnels/监控建议）。

### 2.3 M8-03 前端（APPROVE）
- `ignoreIncoming` 打断门闸：`interrupt()` 后忽略在途音视频（同步早退 + 异步解码后检查并 close bitmap），`startReply()` 解除；离线 Vitest（`f472b2b`）与假 WS smoke 均覆盖；公网实测打断 59ms、0 重排程/重绘、清画布/停源。
- 350ms jitter lead 覆盖公网 p95≈138.5ms；max≈417ms 由重锚定/`staleNewest`/`takeLatest` 兜底；公网实测首音视频 3.55/3.59s、连续 28 帧/8 不同采样、人脸像素正确、清理正常。
- `f472b2b` P2 离线单测已通过；`M8-03-front.md` 基线更新 15 文件/61 条。

## 3. P2 后续建议（不阻塞 M8 APPROVE）

1. **公网/部署复测**：`07a5e43` 尚未部署到线上静态站（front 需在部署后做最终线上真实人像底档复测并确认线上 bundle 含 `ignoreIncoming`/350ms lead；公网继续采样 `late/reanchor/dropped`，必要时评估 lead 400–450ms 或 UI 提示）。
2. **极端清理边界**：M8-01 30s producer join / 25s task wait 超时后仍会释放锁或 deferred cleanup；建议超时后标记 bridge/omni context 不健康并禁止新 turn，或强制终止/重建 omni 上下文，避免残留线程与下一轮并发；cancel 分支补 decode 线程 join。
3. **音频顺序回归**：`backend/scripts/m8_realtime_e2e.py` 可复用 M8-01 bench 的逐字节 WAV 顺序校验，确保公网路径也覆盖 P1-1 回归。
4. **首轮 init 与锁**：`reply.start` 早期化已改善契约时序，但等待后台 omni init 时持 `op_lock` 可能造成并发 create 短暂 `QUEUE_BUSY`；后续可评估独立 init 状态/锁粒度或 warm context 池（需契约/权限方案先行）。
5. **隧道稳定性**：服务器↔node-3 18092 反向隧道多次失效是公网中断主因；持续运行 keep_tunnels/主动探测，并在健康接口暴露 bridge 可达性供前端提示。

## 4. 结论

**M8 最终结论：APPROVE。** M8-01/02/03 的 P1 全部关闭，P2 主要项已处理；独立测试/构建/静态审查通过，真实 node-3 与公网证据与报告一致。剩余为部署后公网静态站复测与 P2 级健壮性优化，不阻塞 M8 验收。
