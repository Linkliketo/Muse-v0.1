# REVIEW — MUSE-OPS-01（ASR 端口误读 bridge URL 修复）

- 结论：**APPROVE（通过；附 2 条 P2 建议，不阻塞）**
- 审查范围：commit `edd12c0`（仅 `gpu_workers/services/asr/config.py`、`gpu_workers/tests/test_asr_config.py`）
- 审查日期：2026-12-30
- 审查人：Muse-PR

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 根因修复 | PASS | `config.py:75-80`：端口只读 `CONSENT_ASR_PORT`（`isdigit` 校验，否则默认 `18091`），主机只读 `CONSENT_ASR_HOST`（否则默认 `127.0.0.1`）；不再读取 `BRIDGE_PORT`/`BRIDGE_HOST`/`MODEL_BRIDGE_BASE_URL`，与 `.env` 中 bridge 18092 / ASR 18091 分离一致 |
| 死代码清理 | PASS | 已删除 `_parse_port_from_base_url` 与 `urllib.parse.urlparse` 导入；全仓无残留调用 |
| 环境优先级 | PASS | `_get()` 保持进程环境变量 > `.env` > 默认；`CONSENT_ASR_PORT=18191`、`CONSENT_ASR_HOST=0.0.0.0` 覆盖生效 |
| 单元测试 | PASS | `test_asr_config.py` 2 项：仅含 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`/`BRIDGE_PORT=18092` 时仍为 `127.0.0.1:18091`；环境变量覆盖为 `0.0.0.0:18191`。独立运行 `backend/.venv/Scripts/python.exe -m pytest gpu_workers/tests -q -o addopts=""` → **18 passed**（含既有 ASR/文本匹配测试，全部通过） |
| 入口接线 | PASS | `gpu_workers/services/asr/main.py` 通过 `load_settings()` 取 host/port，CLI `--host/--port` 仍可覆盖；启动入口正确 |
| 范围/安全 | PASS | 仅修改 2 个 `gpu_workers/` 文件；无密钥/连接信息/依赖变更；无契约/后端/前端改动 |
| 线上证据 | PASS（报告） | 报告确认线上 consent verify 200、session 201、turn-mp4 200（13.55s）、video/audio 200、DELETE 200；本机/阿里云 18091/18092 ready=200，保活脚本已运行。与 M2/M6 验收中 18091/18092 分离配置一致 |

## 2. P2 建议（不阻塞）

1. **`.env` 中 `CONSENT_ASR_PORT` 覆盖测试**：当前 2 个单测覆盖了“忽略 bridge URL/BRIDGE_PORT”与“进程环境变量覆盖”，建议补一条 `.env` 文件内 `CONSENT_ASR_PORT=18191`/`CONSENT_ASR_HOST=...` 生效的用例，以及非法值（如 `abc`/空串）回落 18091 的边界用例，防止后续重构回退。
2. **行尾与文档卫生**：`config.py` 本次 diff 显示整文件 257 行改动（应为行尾 CRLF→LF 导致），实际功能改动仅端口/主机片段；建议后续保持文件行尾稳定以减小 diff 噪声。另 `gpu_workers/reports/M1-model.md` 历史记录仍写 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091`，属旧记录，不影响当前行为，可在文档清理时更新注释。

## 3. 结论

**MUSE-OPS-01 APPROVE。** 修复精准、测试通过、线上端到端已验证；ASR 端口与 bridge URL 解耦完成，无阻塞问题。
