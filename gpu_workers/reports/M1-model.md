# MUSE-M1-03 交付报告（Muse-model）

- 任务：M1 授权核验 CPU ASR 服务 + 内部模型接口对齐（`docs/tasks/M1-03-model.md`）
- 状态：CPU ASR 服务已实现并通过单测与真实音频冒烟；已按 `contracts/internal-model-api.md`（v0.1-M1-draft，Muse-back 起草）对齐字段与错误码
- 修改范围：仅 `gpu_workers/`
- Commit：`56ddb10`（M1 ASR 服务实现）；报告回填见紧随其后的文档小提交

## 交付文件

| 文件 | 说明 |
| --- | --- |
| `gpu_workers/services/asr/app.py` | FastAPI 应用：`GET /health/ready`（加载前 503/就绪 200）、`POST /v1/verify-consent`（multipart 或 JSON base64）、错误码 |
| `gpu_workers/services/asr/engine.py` | 常驻 faster-whisper CPU int8 引擎，线程池 + 锁串行化，不阻塞事件循环 |
| `gpu_workers/services/asr/text_match.py` | 文本归一化、中文数字转阿拉伯数字、4 位数字提取、相似度与 `matched` 判定 |
| `gpu_workers/services/asr/config.py` | 读取根 `.env` + 环境变量（不覆盖进程环境），显式 UTF-8，路径用 `pathlib` |
| `gpu_workers/services/asr/main.py` | `python -m services.asr.main` 入口，支持 CLI 覆盖 host/port/model-dir 等 |
| `gpu_workers/services/asr/README.md` | 接口字段、错误码、启动与测试说明 |
| `gpu_workers/scripts/setup_asr_venv.ps1` / `run_asr.ps1` | 创建独立 `.venv-asr`（Python 3.12）；一条命令启动服务 |
| `gpu_workers/requirements/asr-worker.txt` / `asr-dev.txt` | 服务依赖（含 `av>=11,<16` 兼容钉定）与测试依赖 |
| `gpu_workers/tests/test_asr_text.py`、`test_asr_app.py`、`smoke_asr.py`、`gen_sapi_samples.ps1` | 16 个单测/接口测试 + Windows SAPI 中文语音与静音活服务冒烟 |
| `gpu_workers/scripts/download_manifest.json`（新增 `asr` 组） | `Systran/faster-whisper-small`（ModelScope 镜像 `pengzhendong/faster-whisper-small`），4 文件 486,212,372 字节 |
| `gpu_workers/config/workers.example.env`、`gpu_workers/README.md`、`gpu_workers/reports/model-manifest.md`、`gpu_workers/tests/README.md` | 配置/文档更新 |

模型权重已下载到仓库外 `D:/Sentiluna/models/faster-whisper-small/`（4 文件，字节数校验通过），不入 git。

## 启动与健康检查

```powershell
cd D:\Sentiluna\Muse\Muse-v0.1\gpu_workers
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_asr_venv.ps1   # 首次
python scripts\download_models.py --source modelscope --only asr                # 首次
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_asr.ps1         # 启动 127.0.0.1:18091
```

实测（根 `.env` 读取：`CONSENT_ASR_MODEL=small`、`CONSENT_ASR_MODEL_DIR` 未设时默认 `D:/Sentiluna/models/faster-whisper-small`、`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091`、`CONSENT_MATCH_THRESHOLD=0.80`）：

```text
# 启动后首次探测（模型加载中）
HTTP 503
{"service":"consent-asr","ready":false,"status":"loading","asr_backend":"faster-whisper","asr_model":"small","asr_version":"unloaded","model_dir":"D:\\Sentiluna\\models\\faster-whisper-small","device":"cpu","compute_type":"int8","language_default":"zh","loaded_at":null,"service_version":"0.1.0"}

# 约 2-5 s 后就绪（实测 ready_ms 约 1.5-4.4 s，本机 Intel Core Ultra 5 125H，8 线程 CPU int8）
HTTP 200
{"service":"consent-asr","ready":true,"status":"ready","asr_backend":"faster-whisper","asr_model":"small","asr_version":"1.2.1","model_dir":"D:\\Sentiluna\\models\\faster-whisper-small","device":"cpu","compute_type":"int8","language_default":"zh","loaded_at":"2026-12-27T14:04:15+00:00","service_version":"0.1.0"}
```

## 真实音频冒烟结果

测试音频：Windows SAPI 中文语音（Microsoft Huihui Desktop）生成 3 段 WAV，challenge_text 固定为 `我同意使用我的声音进行科研预览，授权编号是 4827。`，`language=zh`，阈值默认 0.80。

| 用例 | 转写 transcript | similarity | digits（期望 -> 识别） | matched | latency_ms |
| --- | --- | ---: | --- | --- | ---: |
| `consent_ok.wav`（朗读 4 8 2 7） | 我同意使用我的声音进行科研预览，授权编号是4827。 | 1.0 | 4827 -> 4827 | true | 3166 |
| `consent_wrong_digits.wav`（朗读 9 1 5 3） | 我同意使用我的声音进行科研预览，授权编号是9153。 | 0.8333 | 4827 -> 9153 | false | 2301 |
| `consent_no_digits.wav`（未读编号） | 我同意使用我的声音进行科研预览。 | 0.7692 | 4827 -> 空 | false | 2144 |
| `silence_1s.wav`（1 s 静音） | （空字符串） | 0.0 | 4827 -> 空 | false | 43 |
| JSON base64 同一 `consent_ok.wav` | 我同意使用我的声音进行科研预览，授权编号是4827。 | 1.0 | 4827 -> 4827 | true | 2478 |

- `smoke_asr.py` 退出码 0，`failures: []`。
- 契约错误码由 pytest 覆盖：`400 VALIDATION_ERROR`（缺 challenge_text / 非 base64 / 不可解码 / 非 multipart-json）、`413 FILE_TOO_LARGE`（>1MB 测试上限）、`503 MODEL_UNAVAILABLE`（未就绪）、静音返回 200 空 transcript 不通过；活服务实测 `text/plain` 返回 `400 {"code":"VALIDATION_ERROR","message":"use multipart/form-data or application/json"}`。
- 音频时长 4-6.6 s，CPU 推理 2.1-3.2 s/次（含 PyAV 解码与 VAD）；请求在引擎锁上串行执行，避免 CPU 过载。

## 单测输出摘要

```text
.\.venv-asr\Scripts\python.exe -m pytest tests -q
................                                                         [100%]
16 passed in 0.54s

python scripts\download_models.py --source modelscope --only asr --check-urls
  OK HTTP 200 config.json / tokenizer.json / vocabulary.txt
  OK HTTP 206 model.bin
  URL check done: failed=0
python scripts\download_models.py --source modelscope --only asr
  Done: downloaded=4, skipped=0, failed=0 (486,212,372 bytes verified)
```

环境注意：faster-whisper 1.2.1 依赖的 `av` 在 Windows 上自动解析到 19.1.0 时会报 `TypeError: open() got an unexpected keyword argument 'metadata_errors'`；已在 `requirements/asr-worker.txt` 钉定 `av>=11,<16`（实测 15.1.0 正常）。另外曾尝试用 1 秒静音做加载预热，因 Whisper 在纯静音上易幻觉导致就绪耗时 26 s，已移除；当前就绪约 4.4 s，首个请求正常。

## 契约对齐状态（`contracts/internal-model-api.md`）

- Muse-Back 已落盘 `contracts/internal-model-api.md`（v0.1-M1-draft），内容与 Muse-model 提议字段一致。本服务已逐项对齐：
  - 统一错误体 `{"code":"...","message":"..."}`；错误码 `400 VALIDATION_ERROR`、`413 FILE_TOO_LARGE`、`503 MODEL_UNAVAILABLE`、`500 INTERNAL_ERROR`（非 multipart/JSON 归入 400 VALIDATION_ERROR）。
  - 响应 200 字段：`transcript`、`similarity`、`matched`、`challenge_text`、`threshold`、`digits_expected`、`digits_found`、`model`、`language`、`duration_ms`、`latency_ms`（已移除提案阶段的非契约字段 `transcript_normalized`/`digits_matched`/`service_version`）。
  - 静音/纯噪音（VAD 后无语音）按契约返回 200 + 空 `transcript` + `matched=false`（原实现为 400，已改）。
  - `GET /health/ready` 503/200 必需字段齐全（就绪响应附带 `model_dir`/`loaded_at`/`language_default`/`service_version` 作为诊断扩展字段）。
- 端口：M1 只有本服务，直接监听 `127.0.0.1:18091`；M2 暂缓（`docs/decisions/M2-defer-web-first.md`），未来 `session_bridge` 复用同一端口（同 FastAPI 应用按路由前缀挂载，或由 bridge 反代），无需改端口。
- M2 占位文档保留在 `gpu_workers/services/session_bridge/README.md`（`/v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream` 仅描述不实现）。
