# REVIEW — MUSE-M1-03（Muse-model，CPU 授权核验 ASR 服务）

- 结论：**APPROVE**（M1 范围内通过；含 5 条非阻塞改进建议/跨团队提醒）
- 审查范围：commit `56ddb10` + `6153442`（仅 `gpu_workers/`）
- 审查日期：2026-12-27
- 审查人：Muse-PR

## 1. 逐项核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录纪律 | PASS | 两个 commit 仅动 `gpu_workers/`（22 文件）；无 `.venv-asr`、模型权重、wav 样本入库（`git ls-files gpu_workers` 无命中）；`gpu_workers/tmp/m1_samples/*.wav` 为本地冒烟产物且被 `gpu_workers/.gitignore` 的 `tmp/` 忽略 |
| 密钥/大文件/UTF-8 | PASS | 无密钥字面量；全部文本 UTF-8；模型权重在仓库外 `D:/Sentiluna/models/faster-whisper-small`（路径走 `CONSENT_ASR_MODEL_DIR`/`MUSE_MODELS_ROOT`/默认值，非硬编码到代码逻辑） |
| 常驻进程与预热门禁 | PASS | 模型 `WhisperModel(..., local_files_only=True)` 在 lifespan 后台线程加载一次常驻；`GET /health/ready` 加载前 503 `status=loading`、就绪后 200（含 `asr_backend/asr_model/asr_version/device/compute_type` 及诊断扩展字段）。独立实测：首次探测 503 → 约 1 秒后 200 |
| 异步铁律 | PASS | 推理调用 `await run_in_threadpool(asr_engine.verify, ...)`，引擎内用 `threading.Lock` 串行化，不阻塞事件循环；单次实测 2.5–3.1s |
| 上传安全 | PASS | multipart 上传分块读取并累计字节上限（`max_audio_bytes`，默认 50MB，超出 413 `FILE_TOO_LARGE`）；JSON base64 先限制字符串长度再 `validate=True` 解码并二次校验字节数；音频只写入 `tempfile.TemporaryDirectory(prefix="muse_asr_")`，文件名固定 `input{suffix}` 且 suffix 白名单（`.wav/.mp3/.ogg/.oga/.webm/.m4a/.flac/.mp4`）或按魔数推断，无用户路径拼接 → 无路径穿越；临时目录自动清理 |
| 契约一致性（`contracts/internal-model-api.md` v0.1-M1-draft） | PASS | 监听 `127.0.0.1:18091`；错误体 `{"code","message"}`，错误码 400 `VALIDATION_ERROR` / 413 `FILE_TOO_LARGE` / 503 `MODEL_UNAVAILABLE` / 500 `INTERNAL_ERROR`；200 响应字段 `transcript/similarity/matched/challenge_text/threshold/digits_expected/digits_found/model/language/duration_ms/latency_ms` 一致（已移除提案阶段非契约字段）；静音/纯噪音按契约 200 + 空 transcript + `matched=false`；multipart 字段 `audio`、`challenge_text`、可选 `language`/`threshold` 与契约一致（额外兼容 `file` 字段不冲突）；JSON base64 方案 b 支持 |
| 文本匹配正确性 | PASS | 中文数字归一（四八二七→4827、四千八百二十七→4827）、NFKC、去标点空白；`matched = similarity >= threshold AND 4 位数字命中`；独立实测正确样本 `similarity=1.0, matched=true, digits_found=4827`；作者报告错数字 0.8333 false、无数字 false、静音 false |
| 测试 | PASS | 独立运行 `gpu_workers/.venv-asr/Scripts/python.exe -m pytest tests -q` → **16 passed**；`test_asr_app.py` 覆盖 503→200、后台加载、multipart/JSON、缺参/非 base64/超限/未就绪/静音/非 multipart-or-json 等；`smoke_asr.py` 活服务冒烟记录完整 |
| 独立性与依赖隔离 | PASS | 独立 `.venv-asr`（`setup_asr_venv.ps1`），依赖钉定 `av>=11,<16`（规避 PyAV 19 Windows 回归）；未污染 `backend/.venv` 或 FlashHead venv |

## 2. 非阻塞建议 / 跨团队提醒

1. **异常分类（`gpu_workers/services/asr/engine.py:115-130`）**：`verify()` 把 `transcribe` 阶段的所有异常包装为 `AudioDecodeError`（→ 400 `VALIDATION_ERROR`），但契约中推理内部错误应为 500 `INTERNAL_ERROR`。建议后续区分音频解码失败（400）与模型推理异常（500/503），M1 不阻塞。
2. **multipart 先完整解析后限流（`gpu_workers/services/asr/app.py:95-115`）**：`await request.form()` 在分块计数前已把上传内容交给 Starlette multipart 解析（文件部分会落盘 spool）。当前服务只绑定 `127.0.0.1` 且后端先做大小校验，风险可接受；若未来改绑内网/隧道地址，建议增加 `Content-Length` 预检与 Starlette `max_files/max_part_size` 限制。
3. **内部服务无鉴权令牌**：与 `contracts/internal-model-api.md` 一致（仅回环），但若 M2 起服务监听非回环地址或在隧道中暴露，需加内部 Bearer token 并更新契约（提请 captain/M2 注意）。
4. **挑战数字避免前导零（跨团队提醒 Muse-back）**：`extract_four_digits` 用 `\d{4}`，ASR 转写常把前导零读丢（如 `0421`→`421`）；建议后端生成随机 4 位挑战码时取 1000–9999（无前导零），避免误判用户朗读正确却核验失败。
5. **`contracts/internal-model-api.md` 仍为 v0.1-M1-draft**：字段三方（文档/后端/本服务）已对齐，请 captain 按流程批准冻结；另本地 `gpu_workers/tmp/m1_samples/` 建议定期清理（不进入 git，无阻断）。

## 3. 证据命令

```text
gpu_workers/.venv-asr/Scripts/python.exe -m pytest tests -q        -> 16 passed
启动 services.asr.main --port 18091:
  GET /health/ready 首次 -> 503 (loading)，随后 -> 200 (ready, asr_version=1.2.1, device=cpu, compute_type=int8)
  POST /v1/verify-consent (consent_ok.wav, UTF-8 challenge_text) -> 200 similarity=1.0 matched=true digits_found=4827 latency_ms≈2.6s
  POST /v1/verify-consent (text/plain) -> 400 VALIDATION_ERROR
git ls-files gpu_workers | grep -E "\.venv|\.wav|\.bin"     -> 无
```
