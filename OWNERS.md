# Muse-v0.1 目录归属与协作边界（OWNERS）

> 所有 Agent 必须在自己的独占目录内写文件；跨目录修改需经 herdr 向目录负责人申请，越权写直接打回。

## 1. 目录所有权

| 目录 / 文件 | 独占负责人 | 说明 | 修改他人目录方式 |
| --- | --- | --- | --- |
| `article/` | 人类用户（全员只读） | 参考资料，禁止修改、禁止写入密钥/权重 | 不允许 |
| `contracts/` | Muse-back（**须经 Muse-captain 批准**） | OpenAPI、WS 契约、事件枚举 | 申请 -> Muse-PR 契约一致性检查 -> Muse-captain 拍板 |
| `docs/` | Muse-captain | 任务总表、里程碑、验收记录 | 提申请，captain 代写 |
| `infra/` | Muse-captain | Nginx、部署脚本等 | 提申请 |
| 根目录配置：`README.md`、`.gitignore`、`.env.example`、`OWNERS.md`、`docker-compose.yml` | Muse-captain | 不接受他人直接修改 | 提申请 |
| `backend/` | Muse-back | FastAPI 后端、Alembic、`backend/` 内 `.venv`、`backend/reports/` | 提申请 |
| `frontend/` | Muse-front | React+TS+Vite+Tailwind、`frontend/` 内 `node_modules` | 提申请 |
| `gpu_workers/` | Muse-model | 模型 Worker、下载/预热/基准脚本、`gpu_workers/reports/` | 提申请 |
| `reviews/` | Muse-PR | 代码审查报告与审查脚本 | 提申请 |
| `tests/e2e/` | Muse-PR | 跨模块端到端测试 | 提申请 |

## 2. 共享目录下的 Git 铁律

本项目 5 个 Agent 共享同一物理目录 `D:\Sentiluna\Muse\Muse-v0.1`（单 `main` 分支，无 worktree）。

1. 严禁 `git checkout -b` / `git switch` / `git reset --hard` / `git rebase`。
2. 提交时**只 `git add <自己的独占目录>`**，严禁 `git add .`、`git add -A`、`git commit -a`。
3. 提交前用原子锁互斥：`backend/`/`contracts/` -> `.git/muse-git.lock`；`frontend/` -> `frontend/.git-lock`；`gpu_workers/` -> `gpu_workers/.git-lock`；`reviews/`+`tests/e2e/` -> `reviews/.git-lock`。锁文件用 `os.open(path, O_CREAT|O_EXCL)` 创建，commit 完成后删除；等待超过 60s 再报阻塞。
4. 提交信息格式：`<role>: <type>(<scope>): <subject>`，如 `Muse-back: feat(auth): add JWT login`。
5. 绝不提交 `.env`、任何密钥、模型权重、`.venv`、`node_modules`、上传/输出文件。

## 3. 验收流转

```
作者交付 [DONE] -> Muse-PR 审查 (APPROVE / REQUEST_CHANGES) -> Muse-captain 业务与集成验收
```

- 安全/密钥/越权/大文件入库属于 Muse-PR **一票否决**项，captain 不得放行。
- 契约变更：Muse-back 起草 -> Muse-PR 检查前后端模型三方一致性 -> Muse-captain 书面批准 -> 写入 `contracts/CHANGELOG.md` -> 冻结。

## 4. 技术栈与端口（v0.1 冻结，见契约 §4）

| 组件 | 地址/端口 | 负责人 |
| --- | --- | --- |
| MySQL 5.7（用户阿里云 <YOUR_SERVER_IP>，经 SSH 隧道） | 127.0.0.1:13306 -> 服务器 3306 | Muse-captain（隧道脚本 infra/start_tunnel.ps1） |
| Redis-Q（用户服务器回环 6380） | 127.0.0.1:16380 | Muse-captain |
| Redis-C（用户服务器回环 6381） | 127.0.0.1:16381 | Muse-captain |
| Backend FastAPI | 127.0.0.1:8000 | Muse-back |
| Frontend Vite dev | 127.0.0.1:5173 | Muse-front |
| 部署入口（暂定） | https://sentiluna.linkling.cn（CF tunnel -> nginx -> /var/www/muse-frontend + API/WS -> 127.0.0.1:18100） | Muse-captain |
| ⑤ llama.cpp-omni server | 127.0.0.1:18090 | Muse-model |
| ④ SoulX-FlashHead Lite bridge | 127.0.0.1:18091 | Muse-model |

## 5. 本轮作废项（禁止派单/实现）

- CTEG（53 维 FLAME 灰模 3D 头）管线：作废。
- `interaction_mode = cascade`（外部 ASR -> LLM -> 独立 TTS）：仅枚举预留，不实现。
- 系列名固定 `Mirror / Muse / Mind / Sense / World`，`World` 不改名。
- 非商用科研预览：不接入任何真实支付/充值逻辑。
