# MUSE-M10-01 报告：实时流式卡顿定量 Benchmark 与瓶颈排序

- 任务：`MUSE-M10-01`（Muse-captain -> Muse-model）
- 脚本：`gpu_workers/scripts/m10_bench.py`（复用 WS paced 客户端 + 读取 bridge `m8.profile` 日志 + 解析 `[generate]` 内部计时）
- 数据：node-3 实测原始 JSON 保存在 `$DATA/Muse/logs/m10_bench.json`；日志 `$DATA/Muse/logs/bridge.log`
- 被测服务：node-3 bridge v0.4.0 + M9（预缓冲 1 slice、4 线程 JPEG、时间戳连续、VAD min-speech/cooldown）+ M10 新增采样字段（`slice_embedding_ms`、`decode_*`、token 时间、sender tick/send 统计）
- 测试输入：
  - turn0：`m10_long_16k.wav`（8.19s 真实 SAPI 长问题，16k 单声道）→ 长回复 **153.6s**（3840 帧 / 160 slices）
  - turn1：`user_16k_2.wav`（3.84s）→ **6.72s**（168 帧 / 7 slices）
  - 单次测试会话，实时 paced 20ms/帧上行；测试期间另一测试会话占用 bridge，导致脚本 `create_s` 等待了 83.845s（`QUEUE_BUSY` 重试）；bridge 实际 `create_ms=209`、`fh_prepare_ms=77`、`ref_convert_ms=80`、后台 `omni_init=4673ms`（独立于 turn 计时）。

## 1. 每个回答的长度、首帧与整轮延迟

| 指标 | turn0（长回复） | turn1（短回复） |
| --- | ---: | ---: |
| 输入用户语音 | 8.19s | 3.84s |
| 回复音频时长 | **153.60s** | **6.72s** |
| 回复帧数（25fps） | 3840（7680 个 0x02 帧 / 3840 个 0x03 帧） | 168（336 个 0x02 / 168 个 0x03） |
| slices（24 帧/slice） | 160 | 7 |
| VAD 触发 speech_ms / collected_ms / avg_rms | 5940 / 8060 / 1777.7 | 2360 / 3260 / 1714.1 |
| 距上轮 done | —（首轮） | 3751.7ms（脚本发送下一段语音间隔 ≈4.79s） |
| 首帧 after `reply.start` | **1841.8ms** | **1675.6ms** |
| 整轮 after `reply.start` | **155442.3ms**（≈音频时长 + 1.84s） | **8395.7ms**（≈音频 6.72s + 1.68s） |
| `audio_duration_ms` | 153600（= frames*40） | 6720 |
| 文本 token（SSE content 片段） | 47，is_final=true | 3，is_final=true |
| 媒体时间戳 step | 0x02 全部 **+20ms**（bad=0）；0x03 全部 **+40ms** | 同左（bad=0） |

## 2. 音频/视频到达间隔、停顿与媒体时间戳

### 2.1 客户端到达间隔（wall-clock）

| 指标 | turn0（3840 帧/153.6s） | turn1（168 帧/6.72s） |
| --- | ---: | ---: |
| 0x02 到达间隔 p50 / p95 / max | 13.8 / 40.4 / **79.6ms** | 13.7 / 40.4 / **65.8ms** |
| 0x02 间隔 >40 / >80 / >120 / >200 / >400ms 次数 | 1583 / **0 / 0 / 0 / 0** | 60 / **0 / 0 / 0 / 0** |
| 0x03 到达间隔 p50 / p95 / max | 40.2 / 46.6 / **116.7ms** | 40.1 / 41.3 / **95.2ms** |
| 0x03 间隔 >40 / >80 / >120 / >200 / >400ms 次数 | 1979 / 70 / **0 / 0 / 0** | 92 / 3 / **0 / 0 / 0** |
| 媒体时间戳 0x02 相邻步长 | min=p50=p95=max=**20.0ms**，bad=0 | 同左，bad=0 |
| 媒体时间戳 0x03 相邻步长 | min=p50=p95=max=**40.0ms**，bad=0 | 同左，bad=0 |

说明：每个 40ms tick 内两个 0x02 背靠背发送（间隔 ~0–1ms），下一 tick 约 40ms 后来，因此 0x02 到达间隔分布呈双峰（p50 13.8ms、p95 40.4ms）；以“停顿 >80ms”衡量，直连长回复为 **0**，>120ms 为 0；0x03 视频到达偶有 80–116ms 小簇（>120ms 为 0），但媒体时间戳严格 40ms、客户端按 ts 对齐。Muse-back 公网测试中的成簇（p95 80–140ms、max 375–837ms）来自公网/Cloudflare/隧道传输，因此前端需 jitter buffer；M9 时间戳修复前 reanchor 造成的 >20ms 跳变已不存在（本测试 `audio_ts_step_bad=0`）。

## 3. Loop / 阶段时耗 Benchmark

### 3.1 会话初始化 / 首帧前链路

| 阶段 | 实测（turn0 / turn1） | 说明 |
| --- | ---: | --- |
| `create`（bridge 返回） | 209ms | fh_prepare 77ms，ref_convert 80ms；`omni_init` 后台异步 |
| 后台 `omni_init` | 4673ms | 不占 create，与用户说话并行 |
| `prefill`（用户音频 8.19s / 3.84s） | 257 / 180ms | 占整轮 0.2% / 2.1% |
| decode 首 token（decode start 起） | 113.0 / 118.3ms | 首 token 很快；全部 decode 33103 / 558ms |
| decode 全部 | 33103 / 558ms | turn0 占轮次 21.3%（47 个文本 token，token 间隔 p50 713.6ms / p95 872.0 / max 1061.0ms） |
| 首个 TTS wav 可用（producer 起，含 prefill） | 1063 / 1079ms | 相对 decode start ≈593 / 564ms |
| 首个 slice 生成完成（producer 起） | 1944 / 1812ms | 首 wav + slice 生成 + 队列 |
| 预缓冲等待 `prebuffer_wait_ms` | 822.2 / 790.2ms | 等第 2 个 slice 或 done；占首帧延迟约 44–47% |
| 首帧 after reply.start | 1841.8 / 1675.6ms | 含 prefill+首 wav+首 slice+编码+预缓冲 |

### 3.2 TTS wav 到达间隔（逐 wav 等待）

| 指标 | turn0（153 个 wav / 152 间隔） | turn1（6 个 wav / 5 间隔） |
| --- | ---: | ---: |
| 首个 wav 到达（producer 起） | 1059.9ms | 1075.4ms |
| 最后 wav 到达（producer 起） | 125820.9ms | 4942.7ms |
| 间隔 p50 / p95 / max | 788.3 / 915.3 / **1594.9ms** | 778.5 / 790.3 / **790.3ms** |
| 间隔 mean | 820.8ms | 773.5ms |
| 长间隔（~1.5s）次数 | 6（1553.4/1560.1/1594.9/1583.8/1571.8/1574.6ms；首段另有 145.7ms） | 0 |
| TTS 平均产出速度 | 153.6s 音频 / 125.8s ≈ **1.22× 实时** | 6.72s / 4.94s ≈ 1.36× 实时 |

### 3.3 FlashHead slice 生产与内部细分（160 / 7 slices）

| 阶段 | turn0 p50 / p95 / max (ms) | turn0 累计 (ms) / 占整轮 | turn1 p50 / p95 / max (ms) |
| --- | --- | ---: | --- |
| **slice 总耗时** | **781.5 / 793.2 / 802.4** | 124678.6 / **80.2%** | **775.0 / 781.6 / 781.6** |
| ├ DiT denoise（4 步合计） | 390.6 / 404.7 / 477.7（slice 50.0%） | 62999.1 / 40.5% | 386.3 / 402.2 / 402.2 |
| ├ VAE decode（生成视频帧） | 150.2 / 150.7 / 159.4（19.2%） | 24009.7 / 15.4% | 146.5 / 149.2 / 149.2 |
| ├ 后处理 color correction + motion encode | 69.1 / 69.7 / 71.8（8.8%） | 11054.0 / 7.1% | 67.5 / 68.8 / 68.8 |
| ├ get_audio_embedding（wav2vec，8s 窗口） | 101.3 / 105.1 / 108.1（13.0%） | 15009.3 / 9.7% | 103.4 / 109.9 / 109.9 |
| └ 其他/框架残差（张量转换、同步等） | 70.1 / 82.5 / 171.5（9.0%） | 11606.5 / 7.5% | 74.1 / 84.4 / 84.4 |
| pipeline 总耗时（run_pipeline） | 613.1 / 627.9 / 700.5 | 98678.0 / 63.5% | 603.5 / 623.8 / 623.8 |
| watermark（每 slice 24 帧） | 15.8 / 21.1 / 29.4（2.0%） | 2565.1 / 1.7% | 19.2 / 21.5 / 21.5 |
| JPEG 编码（4 线程，每 slice 24 帧） | 83.6 / 85.7 / 92.9（10.7%） | 13360.6 / 8.6%（与下一 slice 生成重叠） | 84.9 / 90.2 / 90.2 |
| slice 余量（0.96s − slice） | **p50 178.5 / p95 166.8 / max 157.6ms** | — | p50 185.0 / p95 178.4 / max 178.4ms |

注：slices 累加占比与 decode 等阶段相互重叠（生成与 decode/TTS 并行），不能简单相加；slice 生成是整轮 80% 的累计耗时主体。JPEG 平均 p50 83.6ms < slice 781ms，编码线程与 GPU 生成重叠，不在关键路径上；但首帧仍需等首个 slice 编码完成（~0.08s）。

### 3.4 Sender tick 调度、晚醒、发送与网络侧

| 指标 | turn0（3840 帧） | turn1（168 帧） |
| --- | ---: | ---: |
| 预缓冲等待 | 822.2ms | 790.2ms |
| tick 间隔 p50 / p95 / max | **40.2 / 43.6 / 77.2ms** | 40.2 / 43.1 / 55.9ms |
| tick jitter（相对 40ms）p50 / p95 / max | 0.5 / 7.3 / 37.2ms | 0.5 / 7.3 / 27.1ms |
| late_resyncs（>25ms 晚醒计数，不改 ts） | 8 / 3839（0.21%） | 1 / 167（0.6%） |
| late wake max | 42.0ms | 27.8ms |
| tick 间隔 <30 / 30–50 / >50ms 次数 | 73 / 3717 / 49 | 3 / 161 / 3 |
| `underrun_waits` / `slice_wait_total_ms` | 0 / 0.0ms | 0 / 0.0ms |
| WS send 调用 p50 / p95 / max / mean | 5.1 / 25.5 / 77.2 / 7.4ms | 5.1 / 11.6 / 55.4 / 6.7ms |
| 媒体 ts 连续性 bad | 0（20/20ms） | 0 |

发送侧发出时间的抖动主要来自事件循环调度（少量 tick 晚醒、随后立即追赶，p95 43.6ms、max 77.2ms，无 <30ms 的连续大量补发；`late_resyncs` 仅计数）。WS `send_bytes` 的 p95 约 25.5ms（长回复），在 40ms tick 预算内；未见 `underrun_waits` 或 slice 等待。

## 4. 瓶颈排序与量化改造预期

按实测影响从大到小：

### 1) FlashHead slice 生成（当前 p50 781.5ms vs 960ms 音频，余量仅 178.5ms）
- 占整轮累计 80.2%，per-slice 中 **DiT 50% + VAE decode 19% + embedding 13% + 残差 9% + 后处理 9%**。
- 量化潜力（保持 4 步以外单因素估算）：
  - DiT 4 步 → 3 步：节省 ~97.7ms（390.6/4）→ slice ~684ms，余量 **~276ms**（+55%）；4→2 步：slice ~586ms，余量 **~374ms**（+109%）（需精度验证/蒸馏）。
  - VAE decode 优化（fp16/更快 decode/compile）省 30–50% ≈45–75ms → 余量 **~223–253ms**（+25–42%）。
  - embedding 102ms：wav2vec 半精度/滚动缓存/每 slice 计算复用可省 ~50ms → 余量 **~228ms**（+28%）。
  - 后处理（color 21ms + motion encode 48ms）优化/关闭 color 可省 ~20–30ms → 余量 +11–17%。
  - 组合目标 slice **600–650ms** → 余量 **310–360ms**，可覆盖 TTS 偶发 1.5s 间隔的瞬时缺口，降低公网突发叠加时的卡顿概率；首帧也可降 ~0.15–0.2s。
- **最值得改、潜力最大**：DiT 降步/蒸馏或 kernel 优化 + VAE decode 加速（直接释放 100–200ms/slice 余量）。

### 2) TTS wav / decode 节拍（偶发 1.5s wav 间隔）
- 常规 wav 间隔 p50 ~788ms（1s 音频/788ms ≈1.27×实时）但 p95 915ms、max 1594.9ms，长回复中出现 6 次 ~1.5s 间隔（对应约 0.6s 瞬时欠产）。decode token 间隔 p50 714ms/p95 872ms/max 1061ms，TTS 产出节拍基本受 LLM/TTS chunk 节奏限制。
- 影响：1 slice 预缓冲（~0.78s）可吸收单次 1.5s 间隔，但若连续多次或叠加 slice 变慢会触发等待；当前实测 `underrun_waits=0`，属于“余量薄”而非当前主停顿。
- 改造预期：
  - 提升 slice 速度（上项）释放余量，使 1 个 wav 的长间隔被生成余量吸收；或
  - 预缓冲提升到 2 slices：可覆盖更长的 TTS 空窗，但首帧 +0.96s → 首帧约 **2.6–2.8s**（接近 3s 目标），需权衡；可自适应：首轮/低抖动用 1 slice，检测到 wav gap 或公网抖动时切 2 slices。
  - 引擎侧：减少 TTS chunk 间隔/提高 LLM token 并发速度（需改 llama.cpp-omni/模型采样，成本高）。

### 3) 首帧延迟构成（1.68–1.84s）
- 预缓冲 0.79–0.82s 占 44–47%，首个 slice 生成（~0.78s）是下一大项，首 wav 到达约 1.06–1.08s（decode 首 token 仅 113–118ms，prefill 180–257ms，主要等待 TTS 首 wav ~0.56–0.59s）。
- 潜力：slice 降到 ~600ms 可将首帧降 ~0.18s（至 ~1.5–1.65s）；若低抖动场景取消/缩小预缓冲可再省 ~0.4–0.8s（但会牺牲稳定性，不建议默认关闭）；因此优先 slice 优化。

### 4) Sender / 网络发送
- 直连：媒体 ts 完全连续（bad=0），音频到达间隔 >80ms 计数 0，`underrun_waits=0`；tick p95 43.6ms、late_resyncs 8/3839（0.21%），send p95 25.5ms；说明发送侧不是直连卡顿主因。
- 公网：Muse-back 观测到 272 簇、p95 81–138ms、max 375–746ms 的到达簇（Cloudflare/隧道侧），前端 jitter buffer/环形缓冲可吸收；bridge 已通过“不改时间戳的追赶节拍”保持连续性。可选后续：降低 JPEG quality（85→75，编码 ~84ms 预计可降至 ~65–75ms、码率降 20–30%）缓解带宽/簇；但画质有损，优先级低于 slice 优化。

### 5) 水印与 JPEG 编码
- 水印 p50 15.8ms、JPEG p50 83.6ms，均在独立 encoder 线程中完成并与下一 slice GPU 生成重叠；只有首 slice 编码（~0.08–0.1s）进入首帧延迟；不是当前长回复停顿瓶颈。降 JPEG quality 可小幅改善首帧（~10–20ms）与公网码率，非首要。

## 5. 结论与建议

1. **保留 M9 的时间戳连续 + 预缓冲 1 slice**：本测试 153.6s 长回复直连 0 次 >80ms 音频到达停顿、0 次 slice 等待、媒体 ts 全部 +20ms；back 公网长回复也已 PASS（时间戳 step 20/20ms）。
2. **首要优化 FlashHead slice 生成**：DiT（50%）、VAE decode（19%）、embedding（13%）三块占 slice 82%；哪怕把 slice 从 780ms 降到 650ms，余量从 180ms 提升到 310ms（+72%），可显著覆盖 TTS 1.5s 间隔与公网突发。
3. **其次关注 TTS/decode 1.5s 长间隔**：建议同时分析 omni LLM/TTS chunk 节奏（尤其长回复的 6 次 ~1.5s gap）；若引擎不改，可考虑自适应预缓冲（抖动检测/第二轮起 2 slices），但要接受首帧增加 ~0.96s。
4. **公网卡顿**主要是传输侧成簇（bridge 发送侧 smooth、ts 连续）；前端 jitter buffer 与可选 JPEG quality 调整作为辅助。
5. **水印/JPEG/发送**当前不是主瓶颈，后续可维持；关注 send p95 25.5ms（长回复）在更差网络下可能增长。

## 6. 复现

```bash
cd $HOME/code/Muse/gpu_workers
python scripts/m10_bench.py \
  --user-audios $HOME/data/Muse/testdata/m10_long_16k.wav,$HOME/data/Muse/testdata/user_16k_2.wav \
  --bridge-log $HOME/data/Muse/logs/bridge.log \
  --json-out $HOME/data/Muse/logs/m10_bench.json
```

脚本逐轮输出：client 到达间隔/ts step/停顿统计 + bridge `m8.profile`（vad_trigger、ws_turn_producer、ws_turn_sender）+ `[generate]` 内部 DiT/VAE/后处理分段。测试期间为避免影响现网仅运行单会话；因另一测试会话占用 bridge，create 重试等待 83.8s（bridge 自身 create_ms=209）。

## 7. M10-05 slice 生成优化（实施 + 实测对比）

目标：slice p50 ≤650ms（相对 0.96s 槽余量 ≥310ms），保持画质/正确性、不破坏 WS 契约与 turn-mp4。

### 7.1 已实施低风险优化（默认开启，保留可关闭开关）

| 项 | 改动 | 效果（见 7.2） |
| --- | --- | --- |
| 推理路径 | `FlashHeadEngine._run_pipeline_fast()`：`torch.inference_mode` 复制 `FlashHeadPipeline.generate` 的相同数学流程，去掉每步 `torch.cuda.synchronize()`/time/print 调试开销 | 减少同步与日志开销 |
| 输出转换 | 只对输出的 24 帧做 GPU 侧 uint8 转换（原 `run_pipeline` 把 33 帧转 float32 完整拷到 CPU 再 astype），与原始截断语义一致；原地 in-place 运算 | 转换/传输 67–72ms → **~7–9ms** |
| 音频窗口 | streaming 音频用 numpy 环形 buffer 直接移位覆盖，去掉 deque→tolist→np.array 每 slice 转换 | 减少 Python/CPU 开销 |
| 音频 embedding | 直接做零均值/单位方差归一化（与 HF `Wav2Vec2FeatureExtractor` 实测 max diff=0），保留 wav2vec2 原始 fp32；`torch.inference_mode` | bridge 中 `embedding_ms` p50 **101.3→18.6ms**（原受 encoder 线程 GIL 竞争放大） |
| color correction | 仅对实际输出的 24 帧（`videos[:,:,motion_frames_num:]`）做 Lab 颜色迁移，跳过被丢弃的 9 帧；与原逐帧公式一致 | color 21.1→**15.9ms**（省 ~5–6ms，输出保持） |
| 水印/JPEG | 新增 `slice_encoder.py` 独立 **spawn 进程**（`ProcessPoolExecutor(max_workers=1)`）做水印+JPEG（PIL）；向量化水印一次处理整个 slice；避免 PIL/NumPy 与 producer/event-loop 的 GIL/CPU 竞争；失败自动回退进程内 | watermark p50 **15.8→6.3ms**，JPEG p50 **83.6→33.2ms**；producer slice 残差竞争降低 |
| 配置 | 新增 env：`FLASHHEAD_FAST_PATH`(默认1)、`FLASHHEAD_SAMPLING_STEPS`(默认4)、`FLASHHEAD_EMBED_BF16`(默认0)、`FLASHHEAD_CUDNN_BENCHMARK`(默认0，保画质) | 4 步默认；可实验 3 步 |

### 7.2 优化前后 M10 bench 对比（node-3，paced，同一 m10_bench.py）

优化前为 §3 数据（长回复 153.6s/160 slices）；优化后本次实测 turn0 33.6s/35 slices（同 m10_long_16k.wav，模型本次生成较短）+ turn1 3.84s/4 slices（共 39 slices；另短回复验证 8 slices），数据来自 `m10_bench.py` + engine profile（`slice_dit_ms/slice_vae_ms/slice_color_ms/slice_motion_ms/slice_convert_ms`）。

| 指标（p50 / p95 / max，ms） | 优化前（M10 §3 turn0, 160 slices） | 优化后（M10-05 turn0, 35 slices） | 变化 |
| --- | ---: | ---: | ---: |
| **slice 总耗时** | **781.5 / 793.2 / 802.4** | **617.2 / 637.1 / 662.2** | **−164.3ms（−21%）** |
| ├ embedding（wav2vec+准备） | 101.3 / 105.1 / 108.1 | **18.6 / 20.6 / 62.3** | −82.7ms |
| ├ DiT denoise（4 步合计） | 390.6 / 404.7 / 477.7 | 379.6 / 382.4 / 384.9 | −11.0ms（无步数变化，稳定性提升） |
| ├ VAE decode | 150.2 / 150.7 / 159.4 | 147.2 / 148.4 / 148.5 | −3.0ms |
| ├ 后处理（color+motion encode） | 69.1 / 69.7 / 71.8 | 62.5 / 63.0 / 63.1（color 15.9 + motion 46.7） | −6.6ms |
| └ 其他/转换残差 | 70.1 / 82.5 / 171.5 | **7.5 / 12.9 / 13.4** | −62.6ms |
| watermark（off critical path） | 15.8 / 21.1 / 29.4 | 6.3 / 6.6 / 6.9 | −9.5ms |
| JPEG（独立进程/off critical path） | 83.6 / 85.7 / 92.9 | 33.2 / 33.9 / 34.0 | −50.4ms |
| **slice 余量（960−slice）** | **178.5 / 166.8 / 157.6** | **342.8 / 322.9 / 297.8** | **+164.3ms（达 ≥310ms 目标）** |
| 首帧 after reply.start | 1841.8ms | **1526.0ms** | −315.8ms |
| 整轮 after reply.start | 155442ms（153.6s 音频） | 35126ms（33.6s 音频，≈音频+1.5s） | — |
| 短回复 turn1 | 首帧 1675.6ms（6.72s 音频） | 首帧 **1216.9ms**（3.84s 音频，4 slices；slice p50 627.5 / p95 652.2） | −458.7ms |
| TTS wav 间隔 p50 / p95 / max | 788.3 / 915.3 / 1594.9ms | **661.3 / 685.1 / 1325.4ms** | 仍偶发 >1s，p95 改善 |
| sender tick p50 / p95 / max | 40.2 / 43.6 / 77.2ms | 40.2 / **40.9** / 79.7ms | p95 −2.7ms |
| underrun_waits / slice_wait | 0 / 0 | 0 / 0 | 持平 |
| 到达间隔 >80 / >120ms | 0 / 0 音频 | **1（80.2ms，刚过80）/ 0**；短回复 >80=0 | 基本持平 |
| 媒体 ts step bad | 0 | 0（0x02 全 +20，0x03 全 +40） | 保持 |
| 音频顺序/时长/duration | 通过 | 通过（ts_bad=0；duration=frames*40） | 保持 |

- **目标达成**：slice p50 **617.2ms ≤650ms**，p50 余量 **342.8ms ≥310ms**；p95 637.1ms（余量 322.9ms）也达标；max 662.2ms（余量 297.8ms）。
- 短回复 8 slices 验证（`m10_opt_short4`）：slice p50 614.7 / p95 653.0ms；首帧 2906ms（首轮含后台 omni init 等待的测试条件；同轮对比短回复 turn1 为 1216.9ms）；watermark 6.4ms、JPEG 33.9ms。
- `turn-mp4` 实测 200（6.72s 输出），响应字段与 WS 契约未变；`gpu_workers/tests` 23 passed。

### 7.3 DiT 4→3 步质量对比（可选配置，默认不启用）

用同一肖像/同一 TTS 音频切片、同随机种子在独立对比脚本 `scripts/flashhead_opt_compare.py` 中测试（3 slices，GPU1）：

| 变体 | slice 中位耗时 | vs 4-step baseline 像素差异（slice0/1/2） |
| --- | ---: | --- |
| baseline 原 pipeline 4 步 | 677.7ms | — |
| fast 4 步（cudnn/TF32 关） | 619.9ms | mean_abs 0.0 / 0.53 / 0.54；max 0/16/17；>8 像素 0% |
| fast 4 步（cudnn/TF32 开） | 618.2ms | mean_abs 0.64–0.81；max 43–46；>8 像素 0.13–0.31%（速度仅差 ~1.7ms，故默认关闭 cudnn benchmark/TF32 保画质） |
| fast 4 步 + embed bf16 | 623.2ms | 无速度收益（首 slice autocast 预热更慢）；默认关闭 |
| **fast 3 步** | **526.2ms**（省 ~92ms） | **mean_abs 5.12 / 6.13 / 7.82；max 192/193/193；>8 像素 13.4% / 17.1% / 21.7%** |

结论：3 步虽可再省 ~92ms（slice ~526ms，余量 ~434ms），但口型/画面像素差显著（13–22% 像素 >8，最大 190+ 级），**画质不可接受，默认保持 4 步**（`FLASHHEAD_SAMPLING_STEPS=4`），仅在后续有蒸馏/质量验收时再评估。fast 4 步（cudnn/TF32 关）相对原 pipeline 首 slice 像素**完全一致**，后续 slice 平均差 <0.6/255、>8 像素 0%，画质保持。

### 7.4 TTS wav 偶发 1.5s 间隔排查与预缓冲

- 优化后长回复 TTS wav 间隔：p50 661.3ms、p95 685.1ms、max **1325.4ms**（33.6s 音频/33 个间隔；旧 M10 153.6s 曾出现 6 次 ~1.55–1.59s 间隔）。decode token 间隔 p50 568.7 / p95 593.9 / max 659.5ms，且 `omni.log` 中 T2W 单 wav 推理仅 ~70–150ms、`queue_wait=0`，说明长间隔来自 **omni LLM/TTS 文本 chunk 产出节拍**（token 间隔偶发变长/TTS 等待下一文本 chunk），不是 T2W 推理或 bridge 轮询（watcher 15ms，WavStreamReader 即时读）。
- 预缓冲：保持 1 slice（`prebuffer_wait` 639–675ms），优化后 slice 余量 343ms、`underrun_waits=0`、首帧反降至 1.22–1.53s；未启用动态 2-slice（会额外 +0.96s 首帧且无必要）。如未来公网/引擎长间隔增多，可在检测到连续 TTS gap>1.2s 时自适应提升下一轮预缓冲（预留配置点，未默认开启）。

### 7.5 结论

- 达到 M10-05 目标：slice p50 **617.2ms**（≤650ms），余量 **342.8ms**（≥310ms）；首帧 1.53s（长）/1.22s（短），优于优化前；全程 ts 连续、underrun_waits=0、turn-mp4 正常。
- 最大收益来源：消除 bridge 中 encoder 线程 GIL 竞争（embedding 101→18.6ms，残差 70→7.5ms，合计 ~130ms）+ GPU 输出转换/水印/JPEG 优化；DiT/VAE 步数与结构未改，保持画质。
- 后续可选：DiT 降步需质量验收/蒸馏；TTS LLM 节拍需引擎侧优化；公网抖动/前端 jitter buffer 独立处理。
