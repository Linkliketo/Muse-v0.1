# REVIEW — MUSE-M0-03（Muse-model）

- 结论：**APPROVE**（M0 范围内通过；含 4 条非阻塞改进建议）
- 审查范围：commit `dff1e83` + `b55c585`（`5ccbb1b..b55c585`），仅 `gpu_workers/`
- 审查日期：2026-12-27
- 审查人：Muse-PR

## 1. 逐项核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录纪律 | PASS | 两次 commit 仅动 `gpu_workers/`；`gpu_workers/.git-lock` 曾在 `dff1e83` 入库，已在 `b55c585` 删除并写入 `.gitignore`，当前 `git ls-files` 无锁文件 |
| 密钥/大文件 | PASS | `gpu_workers/` 无真实密钥字面量；无权重/媒体入库（仅 README 快照与 JSON 清单）；`reports/arch.txt` 旧非 UTF-8 文件已从工作树与索引移除 |
| UTF-8 | PASS | 全部文本文件 UTF-8；`reviews/static_check.py` 扫描 `encoding` 项为 0（`article/` 排除） |
| 权重路径走配置、仓库外 | PASS | `download_models.py` 默认 `D:/Sentiluna/models`（与根 `.env.example` 一致），可用 `--models-root` 覆盖；`.gitignore` 双层忽略权重扩展名 |
| 下载脚本质量 | PASS | 清单驱动；`--dry-run` 实测 23 文件 17,034,249,055 字节（约 15.9GB）与报告一致；`--check-urls`、`--verify-only` 存在；`curl -L --fail --retry 5 -C -` 断点续传 + 字节数校验；无 `shell=True` |
| 编译/环境脚本 | PASS | `build_llama_omni.ps1` 固定 OpenBMB `llama.cpp-omni` 提交 `a64932ec` 并构建 `llama-omni-server`/`llama-omni-cli`；`setup_flashhead_venv.ps1` 独立 `.venv-flashhead`（Python 3.10 + torch 2.7.1 cu128），不污染 backend venv；3 个 ps1 已由作者 Parser 校验，结构无 `Invoke-Expression` 等危险模式 |
| 模型选型与约束 | PASS | 仅 MiniCPM-o 4.5 + SoulX-FlashHead Lite（GPU0/GPU1 独立进程、127.0.0.1、无跨卡张量并行、无 UDS）；README 明确不实现 cascade/CTEG；`/health/ready` warmup 前 503 的约束已写入 `config/workers.example.env`（`WARMUP_TIMEOUT_SEC`）与 README 规划 |
| 复现自测 | PASS | 本次复审独立执行：`python -m py_compile scripts/download_models.py` OK；`python scripts/download_models.py --dry-run` 输出 15.9GB 一致；manifest 解析正常（3 组、23 文件） |
| 已知限制 | 接受 | 当前主机仅 Intel Arc 核显，M2 真机 GPU 实测需 2×3090 主机；M0 验收标准为环境探测与清单，不阻塞 |

## 2. 非阻塞改进建议（后续里程碑处理，不影响本次 APPROVE）

1. **下载完整性校验仅比对字节数**（`gpu_workers/scripts/download_models.py` `download_file` 约 81-116 行）：建议在 `download_manifest.json` 增加上游 `sha256`（可选字段）并在下载完成后校验，`--verify-only` 同步支持。M2 权重 15.9GB，字节数一致但内容损坏的风险值得防。
2. **默认路径硬编码 `D:/Sentiluna/models`**（`download_models.py` 第 30 行）：可增加从环境变量（如 `MUSE_MODELS_ROOT` / `MINICPMO_MODEL_DIR` 父目录）读取的优先级，`--models-root` 仍最高；非阻塞。
3. **提交流程小瑕疵**：`dff1e83` 提交信息缺少 `Muse-model:` 角色前缀（OWNERS §2.4），且 `gpu_workers/.git-lock` 被误提交过一次（`b55c585` 已修正）。后续请按 `<role>: <type>(<scope>): <subject>` 提交并确保锁文件不入索引。
4. **根 `.env.example` 缺 `FLASHHEAD_WAV2VEC_DIR`**：属 captain 根配置范围，已由作者在报告中提请 captain 评估，PR 不越权修改。

## 3. 证据命令

```text
python reviews/static_check.py           -> secrets/large/encoding 均 CLEAN（gpu_workers 无告警）
python -m py_compile gpu_workers/scripts/download_models.py -> OK
python gpu_workers/scripts/download_models.py --dry-run     -> 23 files, 17034249055 bytes (15.9GB)
git ls-files gpu_workers | grep -i 'arch.txt\|.git-lock'    -> 无
```
