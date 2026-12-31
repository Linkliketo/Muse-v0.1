# MUSE-M10-04 交付报告：900→1400ms 自适应缓冲 + 预缓冲门控 + 慢回落

- 任务：`MUSE-M10-04`
- 修改范围：仅 `frontend/`（`realtimePlayback.ts`、`realtimePlayback.test.ts`、`m3_realtime_smoke.py`、README、本报告）

## 1. 改动

### 1.1 缓冲参数与预缓冲
- 初始 jitter lead **默认 900ms**（可配 `leadSeconds`），最大 **1400ms**（`maxLeadSeconds`）；不再 550→800 上限。
- underrun 时自动增加 **+150ms**（`leadStepMs`），逐次 900→1050→1200→1350→1400 封顶；每次更新下发 worklet `config.rebufferSamples`。
- 稳定回落：**每 2.5s（`leadDecayIntervalSeconds`）回落 50ms（`leadDecayStepMs`）**，下限固定为初始 900ms，不再每帧/每秒快速回落。
- **真实预缓冲门控**：worklet/fallback 只有在 `ctx.currentTime >= startAt` 且环形缓冲 ≥ 当前 lead（初始 900ms 音频样本）时才 `started` 开播；通过 `started` 消息将音频主时钟（视频同步基准）重锚定到实际开播 ctx 时间，避免启动阶段仅缓冲少量音频就开播导致立即 underrun；未达到预缓冲前输出静音、画布等待同步。
- fade-in 默认 **12ms**（`fadeInMs` 8–15ms 可配）；worklet `fadeSamples` 随 config 下发，fallback 同步。
- 保留 `waitForDrained`（含 pending/pumping 与 timer 清理）、半双工 `clientSpeechSeen`（≥160ms）门闸、`ignoreIncoming` barge-in 门闸与 `markReplyDone`/streamEnded 防虚报 underrun。

### 1.2 诊断与测试
- 诊断事件 `start/started/lead/underrun/resumed/drained` + `getDiagnostics()`；`window.__sentilunaPlayback` 可读。
- 单测更新：`realtimePlayback.test.ts` 新增默认 900ms 预缓冲、underrun +150ms、每 2.5s -50ms 回落至 900ms 下限、短 lead 测试；**15 文件 / 66 条通过**。
- `m3_realtime_smoke.py`：成功链路断言初始 config=900ms（14400 samples）；成簇滞后流程调整为首簇 30 ticks 触发 900ms 预缓冲 → 播放耗尽 → 迟到第二簇 → 断言 underrun 后 config ≥1050ms（16800 samples）、无 reset/hard-stop、全样本入队、蓝帧更新；PASS。

## 2. 公网长回复验证

方法同 M10-03：本地当前源码同源反代 → 生产后端/公网 WSS；Playwright + 10.1s 中文 TTS 长提问伪麦克风。

**新参数下成功轮次（Round 1，超长回复 3600 个 0x02 帧 = 72.0s 音频 / 1800 个 0x03 帧，页面文本 820 字）：**

| 指标 | 旧参数（M10-03 baseline，2 轮 83.5s） | 新参数（M10-04 Round 1，72.0s） |
| --- | --- | --- |
| `underrunCount` | 3 次 / 83.5s（≈1.44 次/40s） | **1 次 / 72.0s（≈0.56 次/40s，-61%）** |
| 插入静音总时长 | 2232ms / 83.5s（2.7%） | **520ms / 72.0s（0.72%）** |
| `maxBufferLagMs` | 306ms | **208ms** |
| `lateAudioFrames` | 53 | **21** |
| 0x02 到达间隔 p50 / p95 / max | 0.5–0.7ms / 113.6–120.5ms / 829.8–896.5ms | 0.9ms / 121.9ms / 1105.1ms |
| >200ms 到达簇次数 | 69–82 次/轮 | 105 次/72s |
| 视频绘制间隔 p50 / p95 / max | 34.1–34.3ms / 50.8–51.6ms / — | 34.5ms / 51.3ms / 614.5ms |
| `pushedAudioFrames` vs 接收帧 | 2016/2016、2160/2160 | 3600/3600（无丢帧） |
| 轮末 `currentLeadMs` | 550ms | **900ms（下限）** |

- 新参数下 Round 1 满足目标 **0–1 次 underrun / 40s+**：超长 72s 回复仅 1 次欠载（520ms 静音），随后恢复并保持稳定；lead 变化按设计 900→1050→（每 2.5s -50ms）→900 下限，轮末稳定在 900ms；视频绘制维持 p50≈34.5ms / p95≈51.3ms，无停帧/硬切。
- 同次脚本的 Round 2 因共享 bridge 被并发 e2e 占用返回 `QUEUE_BUSY` 中断（错误发生于触发阶段，非播放/前端问题），该轮未产生播放样本；baseline 对比数据来自 M10-03 两次完整长回复，新数据来自 M10-04 超长 72s 单轮。命令行输出完整保留于本地 bench 日志。
- 结论：900ms 预缓冲 + +150ms 自适应 + 2.5s 慢回落使公网长回复的播放欠载与静音占比显著下降，达到本轮目标；后续可继续按实际网络采样评估是否默认初始 1000–1200ms。

## 3. 验证汇总

- `npx tsc --noEmit`：零报错
- `npm test`：**15 文件 / 66 条通过**
- `npm run build`：通过
- `m3_realtime_smoke.py`：PASS（桌面/移动成功、成簇滞后 900ms 预缓冲+1050ms 提升、半双工、REST 503/WS close）
- 公网长回复 Round 1 数据见上（72.0s 音频，underrun 1，maxBufferLag 208ms，lead 900ms 下限）。
