# M10 验收记录（实时卡顿 Benchmark 与修复）

- 验收人：Muse-captain
- 日期：2026-12-31
- 结论：**M10 通过并已上线**（剩余卡顿显著下降：欠载静音 2.7% → 0.72%）

## Benchmark（修复前）

- 模型 `gpu_workers/reports/M10-stream-benchmark.md`：长回复 153.6s/160 slices，首帧 1.84s；slice p50 781.5ms vs 960ms 槽 → 余量仅 178.5ms；内部 DiT 390.6ms(50%)/VAE decode 150.2ms(19.2%)/embedding 101.3ms(13%)/post 69.1ms；TTS wav 偶发 1.5s 长间隔 6 次；水印/JPEG 非主瓶颈。
- 网络 `backend/reports/M10-network-bench.md`：媒体时间戳 40/20ms 全连续；公网 tick 到达 p50 0.02ms（攒包突发）/p95 237.5ms/p99 392.6ms/max 1137ms；音频相对媒体时钟偏移 p50 248/p95 606/p99 942/max 1302ms；零 underrun 需 lead 1302ms；bridge sender 本身稳定（p50 40.2/p95 41.5/max 52.7ms），抖动来自 Cloudflare+SSH 隧道路径。
- 前端 `frontend/reports/M10-playback-bench.md`：公网长回复 83.5s 音频 underrun 3 次、插入静音 2.23s（2.7%）、maxBufferLag 306ms，pushed 无丢帧；主因上游成簇到达。

## 修复与复测（修复后）

- **Muse-front `02b570d`（M10-04）**：初始 lead/预缓冲 900ms；underrun 每次 +150ms 至上限 1400ms；稳定后每 2.5s -50ms 回落至 900ms；fade-in 12ms；保留半双工/ignoreIncoming/markReplyDone。
  - 公网真实 72s 长回复复测：underrun **1 次/72s**（≈0.56 次/40s，旧 1.44 次/40s，-61%）；插入静音 **520ms/72s（0.72%，旧 2.7%）**；maxBufferLag 208ms（旧 306）；pushed 3600/3600 无丢帧。
- **Muse-model `e668aa7`（M10-05）**：fast path（inference_mode、去 sync/print、仅 24 帧 GPU→uint8）；音频环形 buffer + embedding 直接归一化（101.3→18.6ms）；color correction 仅处理输出帧；watermark 向量化 + 独立编码进程（watermark 6.3ms、JPEG 33.2ms）；DiT 3 步画质不可接受（mean_abs 5.1–7.8）默认保持 4 步。
  - slice p50 **781.5 → 617.2ms**（p95 637.1、max 662.2），余量 p50 342.8ms / p95 322.9ms；首帧 after reply.start 长回复 1526ms / 短回复 1217ms；turn-mp4 200；tests 23 passed；部署 node-3 PID 45743。
- **Muse-back `bbf28e6`（M10-06）最终公网 e2e**：
  - 长回复 101.76s 音频/5088a/2544v：仅 1 次 `reply.start`、首帧 1.636s、总 103.826s、时间戳 20/20 连续、RMS 2733、JPEG 全 512 异常 0、到达 p95 77.0/max 893.2ms、音频 offset p50/p95/p99/max = 397/819/1015/1234.8ms（< 前端 max lead 1400ms）、打断 0 后续帧无 done、usage +1 轮/+102s 正确。
  - 两轮 + cooldown PASS（Turn1 offset max 998ms/首帧 1.332s；Turn2 offset max 851ms/首帧 1.925s；回声 20 帧 0.621s 无自动 reply.start；各轮仅 1 次；usage 18→19）。
  - 短回复最差突发：到达 p95 139.2/max 1065.4ms、offset max 1463.6ms（略超 1400ms）；打断 ack 1362ms（前端本地立即停、之后 0 帧）；建议后续 max lead 1500–1600ms 或优化传输路径。

## 部署状态

- 线上 `https://sentiluna.linkling.cn`：`assets/index-B3olOBkj.js` + `index-CeDIjVkv.css`（02b570d 构建）；首页 200。
- node-3 bridge：e668aa7（PID 45743，ready=200）；服务器后端 75e73d8/bbf28e6 文档无代码变更（18100 active）；阿里云 18091/18092 均 200。
- GitHub `main` 已同步（bbf28e6）。

## 后续建议（P2，不阻塞）

1. 前端 max lead 微调 1500–1600ms（覆盖最差突发 offset 1463.6ms），或按 offset 统计自适应提高上限。
2. 网络路径优化：node-3 直接反向隧道/去本地中转/WireGuard/Tailscale 或同云无隧道（M10-network-bench §6）。
3. 模型 P2：FLASHHEAD_SAMPLING_STEPS 时机、cudnn TF32、BrokenProcessPool 处理、150s 长回复复测。
