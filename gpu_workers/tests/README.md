# gpu_workers tests

## M1（已执行）

在 `gpu_workers/` 目录下：

```powershell
# 单元 + API 测试（15 个，不需要真实模型/GPU）
.\.venv-asr\Scripts\python.exe -m pytest tests -q

# 实时服务冒烟（先启动 scripts\run_asr.ps1）
powershell -NoProfile -ExecutionPolicy Bypass -File tests\gen_sapi_samples.ps1
.\.venv-asr\Scripts\python.exe tests\smoke_asr.py
```

- `tests/test_asr_text.py`：文本归一化（全角/标点/中文数字）、4 位数字提取、相似度与 `matched` 语义（含/错数字/无数字/低相似度）。
- `tests/test_asr_app.py`：`/health/ready` 503 -> 200 状态机、multipart 与 JSON base64 两种请求、400/413/503 错误码。
- `tests/gen_sapi_samples.ps1` + `tests/smoke_asr.py`：用 Windows SAPI 中文语音生成 3 段真实 WAV，对运行中的 `127.0.0.1:18091` 做端到端验证。

## M2+（暂缓，等高算力主机）

- 12 字节大端帧头 `>B3xQ` 编解码测试
- 16kHz 重采样与 640 采样点/帧对齐测试
- 肖像 LTX-VAE 潜变量会话级缓存复用测试
- `/health/ready` 预热 503 -> 200 状态机测试（FlashHead）
- WS 打断后队列清空测试
