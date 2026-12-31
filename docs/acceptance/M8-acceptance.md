# M8 验收记录（实时语音直通真正流式化：首帧 ~2s）

- 验收人：Muse-captain
- 日期：2026-12-31
- 结论：**M8 通过**（实时语音直通已达到可用流式体验并在公网实测通过）

## 依据

- Muse-PR 最终 APPROVE：`reviews/M8-review.md`；分项 `reviews/M8-01-model-review.md`（rev.2）、`reviews/M8-02-back-review.md`、`reviews/M8-03-front-review.md`。
- 交付提交：
  - Muse-model：`f4dc2bb`（流式第一版）+ `5e4361c`（P1/P2 修复：wav 数字序 stream reader、安全断开清理、立即 reply.start、LRU 缓存、SERVICE_VERSION 0.4.0）；报告 `gpu_workers/reports/M8-realtime-profile.md`。
  - Muse-back：`65f651e` + `013bc7c` + `65b13a0` + `66ae144`（非阻塞清理+tombstone、e2e 脚本与长回复音频顺序/时长断言）；报告 `backend/reports/M8-realtime-latency.md`。
  - Muse-front：`07a5e43` + `f472b2b`（interrupt 后 ignoreIncoming 门闸、jitter lead 350ms、离线单测、公网实测报告 `frontend/reports/M8-03-front.md`）。
- 关键实测数据：
  - 会话创建 create：0.09–0.23s（同 persona 缓存 106ms；原 4.9–5.4s）。
  - 模型侧真实语速两轮：首帧 after `reply.start` **1.04s / 0.76s**；after speech end 1.84s / 1.56s；slice 中位 770ms（24 帧/slice）；水印 18.9ms/slice、JPEG 89.5ms/slice；underruns=0；9.6s 音频整轮约 10.6s（改造前 18.6s）；打断 5.8ms 且 0 后续帧。
  - 后端服务器直连 e2e：create 0.306/0.373s、start→ready 0.11–0.12s、首帧 after reply.start 1.70/1.77s、帧异常 0、流式帧间隔 p95 38.2ms、打断 55.7/93.0ms、0 后续帧、usage 正确；公网 wss PASS（Cloudflare 固定开销 ws_connect ~1.3s、ping RTT 中位 384ms、帧成簇 p95 138.5ms/max 417ms、打断 617.6ms ≤1s）。
  - 前端公网真实人像底档实测：连接 3.5–4.0s；静音触发后 `reply.start` ~1.43s、首音频 ~3.55s、首视频 ~3.59s（相对 reply.start ≈2.1s）；canvas 连续绘制人脸（28 帧/8 采样正确）；打断本地停 59ms，收到 `reply.interrupted`，在途帧被忽略无重排程；离开释放麦克风/AudioContext/WS。
- Captain 复核：线上已部署 `assets/index-DjK8X4Z-.js` + `index-CeDIjVkv.css`（commit 07a5e43 构建产物），首页 200、`/api/v1/health` 200；阿里云 `18092/health/ready` 200、`18091` 200（keepalive 已升级为健康探测并运行中）。

## 本次优化内容

1. 会话初始化缓存：FlashHead 肖像潜变量按 persona+portrait hash 缓存（LRU 16）、omni context 复用、omni init 后台预热 → create 6s→0.1–0.3s。
2. 真正流式：decode SSE 流式 text_delta；TTS wav 落盘即按数字序读取→resample→FlashHead 每 24 帧 slice 生成→立即 40ms tick 下发（生成/水印/JPEG/发送三级流水线重叠）；修复 0x02 音频 20ms 重复偏移（现 1280B/40ms，`audio_bytes == video_frames*1280`）。
3. 清理与取消安全：断线时取消并 join producer 后再释放 op_lock 与清理临时目录（消除 rmtree 竞态）；后端清理非阻塞 + tombstone 拒重连。
4. 前端：打断后 ignoreIncoming 门闸忽略在途帧；jitter lead 160→350ms 配合时钟重锚定与 staleNewest。
5. 模型保留 turn-mp4 batch 路径（实测 200）。

## 遗留（P2，不阻塞）

- 极端超时（30s/25s）清理边界、cancel 分支 decode 线程 join、首轮 init 持锁可能短暂 QUEUE_BUSY。
- 公网继续采样 late/reanchor/dropped 调整 lead；部署后线上静态站最终复测（本轮已完成公网实测，静态站已更新至 07a5e43 构建）。
- 隧道稳定性（已升级 keepalive 健康探测）。
