# REVIEW — MUSE-M2-01（Muse-model：node-3 2×3090 会话桥接服务）

- 结论：**APPROVE**（M2 模型服务交付通过；附 7 条非阻塞改进建议，建议 M2 集成/后续迭代处理）
- 审查范围：commit `7eeecc8` + `c8a1900`（仅 `gpu_workers/`；报告 `gpu_workers/reports/M2-model.md`）
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 说明：真实 GPU 端到端结果（3 轮 turn-mp4 200、512×512@25fps H.264+AAC、时长 12.48/4.80/19.20s、GPU0 11.96GB/GPU1 6.26GB、18090/18091/18092 health 200）来自报告与 captain 复核；本审查侧重代码/契约/安全/运维脚本质量；M2 集成后端联调由 Muse-back 进行中，完成后另出 M2 验收报告。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录/提交范围 | PASS | 两个 commit 仅动 `gpu_workers/`（15 文件，~1474 行）；无 `.venv`/权重/模型/临时输出入库（`git ls-files gpu_workers` 检查通过）；`__pycache__` 未跟踪 |
| 契约 v0.2-M2 对齐 | PASS | `GET /health/ready`：ready 200 含 `status/service/ready/model/model_version/gpu_index/warmup_done/vram_* /omni_ready`，未就绪 503；`POST /v1/sessions` multipart（`session_id/persona_profile_id/locale/interaction_mode/portrait_file/ref_audio_file`）返回 `{session_id,worker_session_id,status:ready}`，同 `session_id` 幂等；`POST /v1/sessions/{worker_session_id}/turn-mp4`（`audio_file`+可选 `turn_id`）返回 `reply_text/audio_base64/audio_mime_type/audio_base64/video_base64/video_mime_type/duration_ms/latency_ms`；`DELETE /v1/sessions/{id}` 返回 `{closed:true,worker_session_id}` 或 404 `NOT_FOUND`；错误体 `{code,message}`（400/404/413/503/500） |
| 常驻预热与就绪门禁 | PASS | `FlashHeadEngine.load()` 加载一次 Model_Lite+LTX-VAE+Wav2Vec2（`/health/ready` 在 load+warmup 完成前 `ready=False` 返回 503）；`lifespan` 后台线程 load；warmup 合成肖像 + 8s 静音首块；`flashhead_engine.py` 常驻内存，非每次 subprocess；omni 为常驻 llama-omni-server（`omni_client` HTTP + `trust_env=False`） |
| 音频规格/重采样 | PASS | `audio_utils.convert_to_wav16k` 用 ffmpeg 解码并 `-ac 1 -ar 16000 -sample_fmt s16`；`resample_pcm16` 使用 `scipy.signal.resample_poly`（正规抗混叠，非抽点）；TTS wav `concat_wavs_same_rate` 后 `resample_poly` 到 16k；`frames.shape[0] * 640` 对齐 25fps→640 采样/帧；ref_audio 超 15s 截断（实测 65s 会触发 omni APM 异常）；实测输出 512×512@25fps H.264+AAC faststart |
| 单路并发与忙拒绝 | PASS | 全局 `op_lock`（threading Lock 非阻塞获取）：create_session/turn_mp4 并发超限返回 503 `QUEUE_BUSY`；与配置 `max_concurrency=1` 一致；bridge 与 ASR 端口分离（18091/18092，`MODEL_ASR_BASE_URL` 由后端配置） |
| 上传与临时文件安全 | PASS（有 P2） | `_read_limited` 分块累计上限 50MB（超限 413）；临时目录在 `runtime_dir/sessions/{worker_id}`（worker_id 服务端随机 hex，无用户路径）；`turn_id` 替换 `/` `\` 并截断 64；文件都在 runtime 外置目录；未发现用户可控绝对路径；详见 §2-3/§2-4/§2-5 |
| 敏感信息/运维脚本安全 | PASS | 仓库内无连接信息/IP/账号/私钥/SMTP 凭据；`run_omni_remote.sh`/`run_bridge_remote.sh` 仅用 `$HOME`/`$DATA` 环境变量与 `CUDA_VISIBLE_DEVICES=0/1`，无 `sudo`/`killall`/`pkill`/`systemctl`/`rm -rf`/`ssh user@host`；无修改他人进程操作；本地 `gpu-agent-context.md` 未入库；`download_parallel.py` 无密钥 |
| 合规标识 | PASS | `add_watermark` 默认 true，用 PIL 在每帧右下角烧录 `AI GENERATED`；bridge 响应由后端设置 `is_ai_generated=true`/`non_commercial_notice`（M2 后端） |
| 模型完整性教训记录 | PASS | 报告记录 Q4_K_M 字节数正确但 sha256 损坏导致输出退化，已重下并本地/远端 sha256 校验（`1237a97e…`）；其余权重逐个 sha256 核对一致；已记入经验待后续 manifest 强制校验 |

## 2. 非阻塞改进建议（P2，不阻塞本交付 APPROVE）

1. **`download_models.py`/`download_manifest.json` 增加 sha256 强制校验（重要）**：本次 Q4_K_M 大小正确但内容损坏的教训说明仅校验字节数不足；`download_parallel.py`（新）目前也只校验字节数。建议 manifest 增加每文件 sha256，`download_models.py --verify-only` / `download_parallel.py` 下载后校验，失败拒绝落盘/重试。
2. **session_bridge 缺少自动化单元测试**：`gpu_workers/tests/` 目前只有 ASR 测试；建议为 `audio_utils`（resample_pad/trim/空输入）、`app.py`（fake engine/omni 注入：503 ready 门禁、upload 413、QUEUE_BUSY、turn 404/400、DELETE、幂等）增加离线 pytest（无需 GPU），与 ASR 同模式隔离回归。
3. **异步事件循环阻塞**：`app.py` 处理请求时同步执行 `portrait_path.write_bytes`/`ref_raw.write_bytes`/`raw_audio.write_bytes`（最大 50MB）及 `work_dir.mkdir`；建议用 `asyncio.to_thread`；`request.form()` 在大小检查前解析完整 multipart（与 ASR 相同模式，回环内部服务可接受，后续可加 Content-Length 预检/流式解析）。
4. **路径/输入校验**：`turn_id` 仅替换 `/` `\`，`".."` 等仍可能指向 `turns/..`（虽在 session 工作目录内且 backend 传 UUID，但建议用 `^[A-Za-z0-9_-]{1,64}$` 白名单并在冲突时返回 400）；`session_id`/`persona_profile_id` 可校验 UUID 格式；`worker_id` 由服务端生成安全。
5. **会话清理与资源释放**：`DELETE /v1/sessions/{id}` 只移除内存 map，不删除 `runtime/sessions/{worker_id}` 工作目录（长期磁盘累积），也不通知 omni/bridge 释放当前上下文；`turn` 工作目录在返回后未清理（含 debug/用户音频）；建议删除/过期清理磁盘、清除 omni active 上下文与 FlashHead 当前肖像缓存，并在 `DELETE` 与 turn 间加 `op_lock` 防止删除进行中会话；这是 M3 关闭释放资源要求的前置。
6. **异常信息与超时**：`app.py:353` 500 返回 `type(exc).__name__: exc`、`:222` prepare 失败返回异常详情、`omni_client` 错误含上游响应片段（内部 127.0.0.1 服务且 backend 已映射为通用 503，不会透传浏览器，但建议日志保留细节、响应返回通用 message）；`audio_utils.convert_to_wav16k`/`flashhead_engine.mux_mp4` 的 `subprocess.run` 无 `timeout`，损坏输入可能长期占用单路 `op_lock`，建议显式超时（如 60s/120s）。
7. **并发幂等竞态**：`create_session` 的 `session_by_backend_id` 幂等检查在获取 `op_lock` 之前，同一 `session_id` 并发两次可能各创建一个 worker 会话（第二个覆盖映射、第一个成为孤儿）；建议获取 `op_lock` 后再次检查幂等映射。`health_ready` 每次探针调用 `omni_client.health()` 与 `vram_info_mb()`（线程池，5s 超时），高频率探测时注意开销（可加短缓存，非必须）。

## 3. 证据摘要

```text
git show --stat 7eeecc8 c8a1900 -> 仅 gpu_workers/（15 文件）；无权重/venv/密钥入库
grep -rniE "sudo|killall|pkill|systemctl|rm -rf|PRIVATE KEY|ssh .*@" gpu_workers/scripts gpu_workers/services/session_bridge -> 0 命中
git ls-files gpu_workers | grep -E "pycache|\.pyc|\.venv|\.gguf|\.safetensors" -> 0
报告实测：18090 health 200 / 18091 与隧道 18092 health/ready 200；3 轮 turn-mp4 15.0/6.2/21.8s，MP4 512x512@25fps H.264+AAC 12.48/4.80/19.20s；GPU0 11.96GB / GPU1 6.26GB
```

## 4. 结论与后续

- **M2-01（Muse-model）APPROVE**：代码/契约/安全/运维脚本符合要求，真实 2×3090 3 轮 turn-mp4 证据充分；P2 建议（尤其 sha256 强制校验、清理/超时、单元测试）建议在 M3 前完成。
- M2 集成（Muse-back 后端 `MODEL_BRIDGE_BASE_URL=18092` 真实联调）完成后，结合 `reviews/M2-02-review.md` 与真实端到端结果出 M2 验收报告。
