# Muse-v0.1 任务总表（Captain 维护）

- 项目根：`D:\Sentiluna\Muse\Muse-v0.1`
- 共享目录单分支：`main`（无 worktree，严禁切分支）
- 冲突优先级：① 模型覆盖说明 > ② 多Agent协作与接口契约规范 > ③ PRD v2.3
- 作废：CTEG 53 维 FLAME 管线；cascade 模式仅枚举预留不实现；系列名固定 Mirror/Muse/Mind/Sense/World

## 状态机

`TODO -> IN_PROGRESS -> PR_REVIEW -> CAPTAIN_ACCEPT -> DONE`（Muse-PR 一票否决可直接 `REJECTED`）

## M0 地基与契约冻结（已通过，见 docs/acceptance/M0-acceptance.md）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M0-00 | Muse-captain | git init、.gitignore、.env.example、docker-compose.yml、OWNERS.md、docs/ | P0 | docs/tasks/M0-00-infra.md | DONE（M0 通过） |
| MUSE-M0-01 | Muse-back | `contracts/openapi.yaml` + `contracts/ws-protocol.md` + JSON Schema；`backend/` 骨架 `/api/v1/health` 200 | P0 | docs/tasks/M0-01-back.md | DONE（M0 通过） |
| MUSE-M0-02 | Muse-front | `frontend/` Vite+TS+Tailwind 骨架、主题/i18n、路由、API/WS 封装、Mock 页面，`npm run build` 通过 | P0 | docs/tasks/M0-02-front.md | DONE（M0 通过） |
| MUSE-M0-03 | Muse-model | 环境探测报告（原生 Windows/WSL2、Python/CUDA、显卡）、模型与权重下载清单、`gpu_workers/` 目录骨架 | P0 | docs/tasks/M0-03-model.md | DONE（M0 通过） |
| MUSE-M0-04 | Muse-PR | M0 门禁审查：无越权文件、无密钥入库、契约三方一致、backend health 200、frontend build 通过 | P0 | docs/tasks/M0-04-pr.md | DONE（M0 通过，reviews/M0-review.md） |

### M0 关键决策

- 契约冻结记录：`docs/decisions/M0-01-contract-freeze.md`
- 数据库选型：人类用户指示改用 **MySQL + 用户服务器**（替代 PG@5432），连接信息待确认；M1 迁移须用 MySQL 8 等价实现（JSON 代替 JSONB、应用侧 uuid4 代替 gen_random_uuid、utf8mb4）。
- 本机 Docker 不可用 / 无 NVIDIA GPU：M2 真机需可访问的 2×3090 环境。

## M1 门户与角色底档 CRUD（已通过，见 docs/acceptance/M1-acceptance.md）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M1-01 | Muse-back | 认证 JWT、模型列表、角色底档 CRUD、授权核验、会话权限闸、internal-model-api 草案 | P0 | docs/tasks/M1-01-back.md | DONE（M1 通过，6bd425e） |
| MUSE-M1-02 | Muse-front | 门户首页、登录注册、角色底档页、授权核验流程、真实 API 对接 | P0 | docs/tasks/M1-02-front.md | DONE（M1 通过，e0e0cf6；已上线 muse.linkling.cn） |
| MUSE-M1-03 | Muse-model | CPU ASR 授权核验服务 127.0.0.1:18091 + 接口对齐 | P0 | docs/tasks/M1-03-model.md | DONE（M1 通过，6153442） |
| MUSE-M1-04 | Muse-PR | M1 审查与接口测试 | P0 | docs/tasks/M1-04-pr.md | DONE（M1 APPROVE，cca70d1） |

## 后续里程碑（待 M0 冻结后派单）

| 里程碑 | 概要 | 目标日期 |
| --- | --- | --- |
| M1 | 门户与角色底档 CRUD + 授权核验 | M0 后 |
| M2 | 模型引擎单机跑通（保底 turn_mp4） | M1 后 |
| M3 | 实时流式 voice_direct 联调（WS） | M2 后 |
| M4 | 门户完整度、通行票、管理员模型管理、E2E | M3 后 |

## 端口与环境

见 `OWNERS.md` §4 与 `.env.example`。本机 Docker 编排：`docker compose up -d`（PG:5432、Redis-Q:6380、Redis-C:6381）。

## M4 门户完整度与上线准备（当前主线，GPU 暂缓）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M4-01 | Muse-back | 契约扩展 v0.2.0（通行票/账户/订阅/管理端/canAccess）；通行票与权益表与原子兑换；管理员模型管理；非商用与下载控制；审计日志 | P0 | docs/tasks/M4-01-back.md | IN_PROGRESS |
| MUSE-M4-02 | Muse-front | 通行票页、个人中心、设置、管理端模型/通行票、AI 标识与非商用声明、系列订阅、工作台降级态 | P0 | docs/tasks/M4-02-front.md | IN_PROGRESS |
| MUSE-M4-03 | Muse-PR | M4 审查与 e2e 全量测试（通行票并发/权限矩阵/越权/合规/MySQL 5.7） | P0 | docs/tasks/M4-03-pr.md | IN_PROGRESS（backend APPROVE；frontend REQUEST_CHANGES 2 项 P1） |
| MUSE-M4-06 | Muse-front | 界面控件统一「软质压膜浮雕」风格（全站按钮/提示框/输入/交互控件 + 移动端） | P0 | docs/design/soft-emboss-design.md | TODO |

## 当前优先级（2026-12-27 用户指示）

1. 先保证前后端网页服务顺利运行（登录、门户、角色底档、授权核验、M4 门户完整度）。
2. 高算力服务（2×3090 推理）暂缓，等用户提供 GPU 主机接入方式；模型不可用时后端优雅降级 `MODEL_UNAVAILABLE`。
3. 详见 docs/decisions/M2-defer-web-first.md。
