# REVIEW — MUSE-M10-05（Muse-model：slice 生成优化 / 独立编码进程 / M10 benchmark §7）

- 结论：**APPROVE（通过；附 4 条 P2 建议，不阻塞）**
- 审查范围：commit `e668aa7`（`gpu_workers/services/session_bridge/{app.py,config.py,flashhead_engine.py,slice_encoder.py}`、`gpu_workers/scripts/{m10_bench.py,flashhead_opt_compare.py}`、`gpu_workers/reports/M10-stream-benchmark.md` §7）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`py_compile`（app/flashhead_engine）通过；`gpu_workers/tests` → **23 passed**；node-3 实测来自报告 §7（优化后 turn0 33.6s/35 slices、turn1 3.84s/4 slices；短回复 8 slices 验证；turn-mp4 200）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| slice 性能目标 | PASS | 报告实测 slice p50 **617.2ms**（≤650）、p95 637.1、max 662.2；余量 p50 342.8 / p95 322.9 ≥310ms（max 余量 297.8）；首帧 after reply.start 长 1526ms / 短 1216.9ms；underrun_waits=0、slice_wait=0、媒体 ts step bad=0、TTS wav p50 661/p95 685/max 1325ms |
| fast path 数学/输出 | PASS（有 P2 验证项） | `_run_pipeline_fast` 复制 pipeline 的 DiT/VAE/color/motion 流程，`inference_mode` 去掉每步 sync/print；仅对输出 24 帧做 GPU uint8 转换并原地归一化，匹配原 `astype(uint8)` 截断语义；`color correction` 只作用于 24 输出帧；`flashhead_opt_compare.py` 实测 fast4 vs baseline slice0 像素完全一致、后续 ≤0.54 mean_abs、>8 像素 0% |
| 音频/embedding | PASS | 环形 numpy 缓冲左移+写入（等长 128000，`buf[:-n]=buf[n:]` 在 numpy 中为安全重叠拷贝）；`_get_audio_embedding_fast` 零均值/单位方差归一化（报告称与 HF extractor diff=0）、保留 wav2vec fp32、`inference_mode`；embedding 101.3→18.6ms；`start_generation` 新缓冲初始化，`generate_frames` 复用仍兼容 |
| color / watermark / JPEG | PASS | 水印向量化一次处理整 slice；新增 `slice_encoder.py` CPU-only `encode_slice` 由 `ProcessPoolExecutor(max_workers=1, spawn)` 执行并预热；`app.py` 提交失败/异常自动回退进程内 watermark+JPEG；`encode_pool` 在 lifespan shutdown；`jpeg_pool` 改 1 线程仅 fallback；报告 watermark 6.3ms/JPEG 33.2ms、残差 7.5ms；无 GIL 竞争 |
| 配置与默认安全 | PASS（有 P2） | 新增 env `FLASHHEAD_FAST_PATH`(1)、`FLASHHEAD_SAMPLING_STEPS`(4)、`FLASHHEAD_EMBED_BF16`(0)、`FLASHHEAD_CUDNN_BENCHMARK`(0)；默认保持 4 步；3 步对比像素 mean_abs 5.1–7.8 / max ~193 / >8 像素 13–22% 判为不可接受，默认不开；不改变 WS 契约/帧格式 |
| turn-mp4 / 范围 | PASS | 报告 turn-mp4 200（6.72s 输出）、响应字段未变；提交仅 `gpu_workers/` 7 文件，无 contracts/backend/frontend 改动；无密钥/真实 ID/IP 入库（报告无完整 session/reply ID） |
| 兼容性/回退 | PASS | `FLASHHEAD_FAST_PATH=0` 保留原 `get_audio_embedding` + `run_pipeline` 路径；`encode_pool` 创建/提交失败均回退进程内编码，不会阻断流式回复 |

## 2. P2 建议（不阻塞 APPROVE）

1. **`FLASHHEAD_SAMPLING_STEPS` 生效时机（`flashhead_engine.py:load`）**：当前在 `self.pipeline = fhi.get_pipeline(...)` **之后**才写 `fhi.infer_params["sample_steps"]` 并读取 `self.infer_params`；若 FlashHead pipeline 在构造时已将 `sample_steps` 写入 `p.timesteps`，则环境变量 `FLASHHEAD_SAMPLING_STEPS=3` 实际不会改变 `p.timesteps`（对比脚本是手动 `set_timesteps` 才测出 3 步）。建议在 `get_pipeline` 之前设置 `fhi.infer_params`/或直接按采样步数重算并赋值 `pipeline.timesteps`，并在 node-3 用环境变量实测确认；默认 4 步不受影响。
2. **cudnn/TF32 默认声称与实现（`flashhead_engine.py:load`）**：代码仅在 `cudnn_benchmark=True` 时设置 `cudnn.benchmark=True` 与 `matmul.allow_tf32=True`；`False` 时未显式关闭 PyTorch 默认可能开启的 `torch.backends.cudnn.allow_tf32`（conv 默认常为 True）。报告称默认“cudnn/TF32 关、像素保真”，建议在 `cudnn_benchmark=False` 分支显式 `torch.backends.cudnn.allow_tf32=False`、`torch.backends.cuda.matmul.allow_tf32=False`（及 `cudnn.benchmark=False`），使生产行为与对比实验“fast4_nocudnn”一致。
3. **独立编码进程健壮性/退出**：`encode_pool.submit(...).result(timeout=20)` 超时或 worker 崩溃会触发 `BrokenProcessPool`，当前每次异常都回退进程内且可能持续记录异常（功能可降级但日志/性能抖动）；建议对 `BrokenProcessPool` 重建 pool 或禁用 pool 并告警；`lifespan` 使用 `shutdown(wait=False)` 时正在执行的子进程可能残留，建议优雅等待/terminate 策略；另 `encode_slice` 对每 slice 通过 pickle 传输 ~19MB 帧数据，后续可评估共享内存进一步降开销。
4. **回归/质量验收补充**：报告已用 `flashhead_opt_compare.py` 做 3/4 步像素对比；建议把该对比（含 fast4 默认配置与 cudnn/TF32 关闭状态）纳入固定验收脚本并在后续升级 torch/FlashHead 时复跑；另报告 §7.2 优化后 turn0 为 33.6s/35 slices（样本长度与优化前 153.6s 不同），建议补一次 ≥150s 长回复复测确认 `max`/余量与内存稳定；`m10_bench.py` 内部阶段解析新建了 `slice_dit_ms` 等 engine profile 数组（已处理无 `[generate]` 打印），并发 session 时仍建议带 turn 标识过滤。

## 3. 结论

**MUSE-M10-05 APPROVE。** 低风险优化（inference_mode/去 sync/24 帧 GPU uint8 转换/环形音频 buffer/归一化 embedding/24 帧 color/向量化水印/独立 spawn 编码进程）实现正确且默认保留 4 步质量路径；实测 slice p50 617.2ms、余量 342.8ms 达成目标，首帧降至 1.22–1.53s，时间戳/under-run/turn-mp4 回归通过，3 步画质对比结论审慎（默认不启用）。P2 建议可在后续小提交处理。
