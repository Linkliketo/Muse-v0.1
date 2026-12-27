# asr - M1 CPU 授权核验 ASR 服务（Muse-model）

独立常驻进程，绑定 `127.0.0.1:18091`（与 M2 会话桥接服务同端口族；M1 只有本服务的路由，M2 时桥接可挂载到同一 FastAPI 应用或按路由前缀反代，端口不变）。不依赖 GPU。

## 实现

- 引擎：`faster-whisper` 1.2.1（CTranslate2）CPU `int8`，模型 `small`，权重仓库外 `D:/Sentiluna/models/faster-whisper-small`（`scripts/download_models.py --only asr` 下载，约 464 MB），从根 `.env` / 环境变量读取（`CONSENT_ASR_MODEL`、`CONSENT_ASR_MODEL_DIR`、`CONSENT_ASR_DEVICE=cpu`、`CONSENT_ASR_COMPUTE_TYPE=int8`、`CONSENT_ASR_CPU_THREADS`、`CONSENT_ASR_LANGUAGE=zh`）。
- 独立环境：`gpu_workers/.venv-asr`（Python 3.12，`requirements/asr-worker.txt`，不污染 `backend/.venv` 或 `.venv-flashhead`）。
- 加载状态：服务启动后在后台线程加载模型；加载完成前 `GET /health/ready` 返回 503，完成后返回 200（带模型名/版本）。不做静音预热（避免 Whisper 在纯静音上幻觉拖慢启动）；冷启动后首个请求约 4-8 s，后续 3-5 s（本机 CPU，6 秒音频）。
- 非阻塞：转写在线程池中执行，引擎内部用锁串行化 CPU 推理，FastAPI 事件循环不被阻塞。
- 文本匹配：NFKC 归一化、去空白/标点、中文数字转阿拉伯数字（`四八二七` 与 `四千八百二十七` 均归一化为 `4827`）、`difflib.SequenceMatcher` 相似度；`matched = similarity >= threshold 且挑战句的 4 位数字出现在转写中`。阈值取请求 `threshold`，否则 `CONSENT_MATCH_THRESHOLD`（默认 0.80）。

## 端点

### `GET /health/ready`（`GET /health` 同义）

加载中 503：
```json
{"service":"consent-asr","ready":false,"status":"loading","asr_backend":"faster-whisper","asr_model":"small","asr_version":"unloaded","model_dir":"D:\\Sentiluna\\models\\faster-whisper-small","device":"cpu","compute_type":"int8","language_default":"zh","loaded_at":null,"service_version":"0.1.0"}
```

就绪 200：
```json
{"service":"consent-asr","ready":true,"status":"ready","asr_backend":"faster-whisper","asr_model":"small","asr_version":"1.2.1","model_dir":"D:\\Sentiluna\\models\\faster-whisper-small","device":"cpu","compute_type":"int8","language_default":"zh","loaded_at":"2026-12-27T14:04:15+00:00","service_version":"0.1.0"}
```

### `POST /v1/verify-consent`

请求二选一：

1. `multipart/form-data`：`audio`（文件，必填，支持 wav/mp3/ogg/webm/flac/m4a，也接受字段名 `file`）、`challenge_text`（必填）、可选 `language`（默认 `zh`，`auto` 走自动检测）、可选 `threshold`（0-1）。
2. `application/json`：`{"audio_base64":"<base64 或 data URL>","challenge_text":"...","language":"zh","threshold":0.8,"filename":"optional.wav"}`。

200 响应（字段与 `contracts/internal-model-api.md` v0.1-M1-draft 对齐）：
```json
{
  "transcript": "我同意使用我的声音进行科研预览，授权编号是4827。",
  "similarity": 1.0,
  "matched": true,
  "challenge_text": "我同意使用我的声音进行科研预览，授权编号是 4827。",
  "threshold": 0.8,
  "digits_expected": "4827",
  "digits_found": "4827",
  "model": "faster-whisper-small",
  "language": "zh",
  "duration_ms": 6627,
  "latency_ms": 3166
}
```

- 静音/纯噪音（VAD 过滤后无语音）：返回 200，`transcript=""`、`similarity=0.0`、`matched=false`、`digits_found=""`（按契约由后端判不通过），不是 400。
- 无法解码的音频仍返回 400 `VALIDATION_ERROR`。

错误（JSON `{"code":"...","message":"..."}`，与 `contracts/internal-model-api.md` 对齐）：

- `400 VALIDATION_ERROR`：缺 `challenge_text` / 缺音频字段 / threshold 非法 / JSON 解析失败 / 音频为空或无法解码 / 非 multipart 或 JSON
- `413 FILE_TOO_LARGE`：超过 `CONSENT_ASR_MAX_AUDIO_MB`（默认 50 MB）
- `503 MODEL_UNAVAILABLE`：模型尚未加载完成
- `500 INTERNAL_ERROR`：内部错误

## 启动（一条命令）

```powershell
cd D:\Sentiluna\Muse\Muse-v0.1\gpu_workers
# 首次：创建独立环境（Python 3.12）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_asr_venv.ps1
# 首次：下载模型（约 464 MB，ModelScope）
python scripts\download_models.py --source modelscope --only asr
# 启动（读取根 .env；默认 127.0.0.1:18091）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_asr.ps1
```

## 测试

```powershell
cd D:\Sentiluna\Muse\Muse-v0.1\gpu_workers
# 单元 + API 测试（16 个，无需真实模型）
.\.venv-asr\Scripts\python.exe -m pytest tests -q
# 生成 Windows SAPI 中文测试音频（Huihui）并跑活服务冒烟（需先启动服务）
powershell -NoProfile -ExecutionPolicy Bypass -File tests\gen_sapi_samples.ps1
.\.venv-asr\Scripts\python.exe tests\smoke_asr.py
```

## 契约状态

`contracts/internal-model-api.md`（v0.1-M1-draft，Muse-back 起草）已包含与 Muse-model 对齐的字段；本服务已按其对齐：统一错误体 `{"code","message"}` 与错误码 `VALIDATION_ERROR` / `FILE_TOO_LARGE` / `MODEL_UNAVAILABLE` / `INTERNAL_ERROR`，静音返回 200 空 transcript，响应字段与契约 3.3 一致。`/v1/sessions` 与 `WS /v1/sessions/{id}/stream` 仅占位，M2 暂缓。
