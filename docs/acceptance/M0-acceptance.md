# M0 验收记录（地基与契约冻结）

- 验收人：Muse-captain
- 日期：2026-12-27
- 结论：**M0 通过**

## 依据

- Muse-PR 门禁：`reviews/M0-review.md` -> APPROVE（commit ef510bb）；分项 `reviews/M0-01-contract-preview.md`、`reviews/M0-03-review.md`。
- Captain 独立复核：
  - `git ls-files` 无 `.env`/密钥文件入库；唯一 >500KB 跟踪文件为 `article/` 参考 PDF（允许）。
  - `backend/.venv/Scripts/python.exe -m pytest -q` -> 12 passed。
  - `frontend` `npm run build` -> built OK。
  - `GET /api/v1/health`（经 SSH 隧道连用户阿里云 MySQL 5.7.44 + Redis-Q/C）-> 200，`status=ok`。
  - 目录越权：各角色提交仅触及各自独占目录（Muse-PR 核查）。

## 交付清单

| 任务 | 交付 | 证据 |
| --- | --- | --- |
| MUSE-M0-00 | 根配置 .gitignore/.env.example/OWNERS.md/docker-compose.yml、docs/、infra/start_tunnel.ps1、git 仓库(main) | commit 5ccbb1b, 424ca9a |
| MUSE-M0-01 | 契约 v0.1.0 冻结（openapi.yaml、ws-protocol.md、ws-messages.schema.json、CHANGELOG.md）；backend 骨架 health 200 | commit 57e0192, b9249df；docs/decisions/M0-01-contract-freeze.md |
| MUSE-M0-02 | frontend 骨架（React+TS+Vite+Tailwind）、主题/i18n、路由、API/WS 封装、Mock 页面 | commit b306bd6, 4af1140；frontend/reports/M0-front.md |
| MUSE-M0-03 | 环境探测报告、模型/权重下载清单（23 文件 15.86GiB）、gpu_workers 骨架 | commit b55c585；gpu_workers/reports/M0-model.md |
| MUSE-M0-04 | M0 门禁审查 APPROVE、tests/e2e 骨架 | commit ef510bb；reviews/M0-review.md |

## 遗留与风险（带入 M1/M2）

1. 本机为 Intel Arc 笔记本、无 NVIDIA GPU；用户阿里云服务器无 GPU 且内存 1.8GB。M2 真机推理需另提供 2×3090 主机接入方式（阻塞 M2）。
2. 服务器 MySQL 为 5.7.44，CHECK 约束不生效 -> M1 起以应用层校验 + 唯一索引/外键兜底。
3. 契约 M4 扩展项：`/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe` 尚未入 openapi（前端 Mock 已按 PRD 实现）。
4. 前端 WS 对 `is_final`、`audio_duration_ms` 校验需严格必填对齐 schema（M1 复审确认）。
5. 内部模型服务契约 `contracts/internal-model-api.md` 列入 M1。
