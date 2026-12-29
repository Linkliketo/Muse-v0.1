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
| MUSE-M1-02 | Muse-front | 门户首页、登录注册、角色底档页、授权核验流程、真实 API 对接 | P0 | docs/tasks/M1-02-front.md | DONE（M1 通过，e0e0cf6；已上线 sentiluna.linkling.cn） |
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

## M4 门户完整度与上线准备（已通过，见 docs/acceptance/M4-acceptance.md）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M4-01 | Muse-back | 契约 v0.2.0 + 通行票/权益/管理端/canAccess/订阅/审计/bootstrap admin/5 系列公开 | P0 | docs/tasks/M4-01-back.md | DONE（M4 通过，752066f） |
| MUSE-M4-02 | Muse-front | 通行票页、个人中心、设置、管理端、AI 标识与非商用、系列订阅、降级态 | P0 | docs/tasks/M4-02-front.md | DONE（M4 通过，71f982d） |
| MUSE-M4-03 | Muse-PR | M4 审查与 e2e 全量测试 | P0 | docs/tasks/M4-03-pr.md | DONE（M4 APPROVE，6878dde） |
| MUSE-M4-06 | Muse-front | 软质压膜浮雕 + 淡彩胶囊 + footer 署名「CUG刘袁缘课题组」 | P0 | docs/design/soft-emboss-design.md | DONE（M4 通过，71f982d） |

## M5 登录验证与通行票申请（当前主线）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M5-01 | Muse-back | 契约 v0.3.0：邮箱验证码注册/找回密码、SMTP 邮件服务、通行票申请与管理员审核发放（email/account）、审计 | P0 | docs/tasks/M5-01-back.md | IN_PROGRESS |
| MUSE-M5-02 | Muse-front | 验证码注册/找回密码页、通行票申请与我的申请、个人中心发放票展示、管理端审核页、footer 联系方式 | P0 | docs/tasks/M5-02-front.md | IN_PROGRESS |
| MUSE-M5-03 | Muse-PR | M5 审查与 e2e（验证码安全、防枚举、审核并发、明文加密/IDOR、邮件 stub、页脚链接、无密钥入库） | P0 | docs/tasks/M5-03-pr.md | TODO |

## 当前优先级（2026-12-27 用户指示）

1. 先保证前后端网页服务顺利运行（登录、门户、角色底档、授权核验、M4 门户完整度）。
2. 高算力服务（2×3090 推理）暂缓，等用户提供 GPU 主机接入方式；模型不可用时后端优雅降级 `MODEL_UNAVAILABLE`。
3. 详见 docs/decisions/M2-defer-web-first.md。

## M2 GPU 模型引擎（已通过，见 docs/acceptance/M2-acceptance.md）

| 任务 ID | 角色 | 内容 | 状态 |
| --- | --- | --- | --- |
| MUSE-M2-01 | Muse-model | node-3 2x3090 部署 llama.cpp-omni(18090) + FlashHead Lite bridge(18091)、权重、预热、3 轮真机实测 | DONE（c8a1900，PR APPROVE） |
| MUSE-M2-02 | Muse-back | turn-mp4 真实调用/落盘/配权/媒体鉴权、ASR/Bridge 分离、内部契约 v0.2-M2 | DONE（3e72c79/3f46348） |
| MUSE-M2-03 | Muse-front | Studio turn_mp4 录音/上传/播放/AI 标识/下载控制/降级 | DONE（f0ccd14，PR APPROVE） |

## M3 实时流式语音直通（进行中）

| 任务 ID | 角色 | 内容 | 优先级 | 规格文件 | 状态 |
| --- | --- | --- | --- | --- | --- |
| MUSE-M3-01 | Muse-back | 公开 WS、bridge 转发、打断、清理、配额结算 | P0 | docs/tasks/M3-01-back.md | DONE（M3 通过，56912f3） |
| MUSE-M3-02 | Muse-front | 实时模式麦克风推流、音画同步、打断、降级回退 | P0 | docs/tasks/M3-02-front.md | DONE（M3 通过，fb1eace/360bf08） |
| MUSE-M3-03 | Muse-model | bridge 内部 WS 流、VAD、打断、水印、延迟实测 | P0 | docs/tasks/M3-03-model.md | DONE（M3 通过，b011acf） |
| MUSE-M3-04 | Muse-PR | M3 审查与端到端实时流测试 | P0 | docs/tasks/M3-04-pr.md | DONE（M3 APPROVE，ba6b8e0） |

## M7 Bug 排查与文档（已通过，见 docs/acceptance/M7-acceptance.md）

| 任务 ID | 角色 | 内容 | 状态 |
| --- | --- | --- | --- |
| MUSE-M7-01 | back/model | 音色克隆与实时视频根因排查（引擎固定音色；公网成簇+前端 stale） | DONE（APPROVE） |
| MUSE-M7-02 | Muse-model | 云 GPU 全过程详解 LaTeX→PDF（30 页 docs/guides/cloud-gpu-guide.pdf） | DONE（APPROVE） |
| MUSE-M7-03 | Muse-front | 实时播放抗滞后修复 + 「?」HelpTip 收拢小字 + 音色文案中性化 | DONE（c1b635f） |
