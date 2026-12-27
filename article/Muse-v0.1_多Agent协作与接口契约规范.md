# Muse-v0.1 多 Agent 协作与接口契约规范

> **适用范围**：`Muse-captain`、`Muse-model`、`Muse-back`、`Muse-front`、`Muse-PR` 五个编码 Agent 全员共同遵守。  
> **项目根目录**：`D:\Sentiluna\Muse\Muse-v0.1`  
> **参考资料目录**：`D:\Sentiluna\Muse\Muse-v0.1\article`（全员**只读**，不得修改其中原始资料；不写密钥和模型权重）。

---

## 1. 角色分工（你是谁，以及其他角色是谁）

| Agent 名称 | 角色身份 | 负责什么 | 不负责什么（边界） | 代码独占写权限目录 |
| --- | --- | --- | --- | --- |
| **Muse-captain** | **项目总负责人 / 技术集成与验收负责人**（PM + 架构统筹） | 阅读并维护需求优先级；拆任务、定里程碑、通过 herdr 派发任务与催办；审批跨目录/契约变更；仲裁冲突；审查各角色交付物是否完成业务目标；跑整体联调与最终验收；向人类用户汇报进度 | 不越俎代庖大规模写各模块业务实现代码；不能绕过 Muse-PR 的安全/密钥阻断意见强行验收 | 根目录配置（`README.md`、`.gitignore`、`.env.example`、`OWNERS.md`、`docker-compose.yml`）、`docs/`、`infra/` |
| **Muse-model** | **模型工程与 GPU 推理服务负责人**（推理引擎与模型运行时开发） | ⑤ MiniCPM-o 4.5（llama.cpp-omni）与 ④ SoulX-FlashHead Lite 的下载脚本、环境隔离、权重路径配置、常驻预热推理封装、本地推理服务（HTTP/WebSocket）、语音流进出与帧同步、显存/延迟基准测试、模型健康状态与引擎配置上报 | 不写门户登录/通行票/权限 Web CRUD（那是 Muse-back 的活）；不改前端页面；不让后端直接 import 自己 venv 里的 CUDA 代码 | `gpu_workers/` |
| **Muse-back** | **网站后端与调度系统负责人**（FastAPI 业务后端开发） | `backend/` FastAPI 服务；PostgreSQL 表结构与 Alembic 迁移；认证 JWT 与角色权限；模型门户接口与免费/通行票权限控制；角色底档上传与授权核验接口；会话管理（创建/鉴权/配额占位/Worker 路由亲和）；连接 GPU 模型服务的客户端桥接；维护 `contracts/` 契约文件 | 不直接加载 PyTorch/CUDA 模型到后端进程；不改 `gpu_workers/`、`frontend/` 代码；不私自修改未经 captain 批准的接口契约 | `backend/`、`contracts/`（**修改前须先在 herdr 获 captain 批准**） |
| **Muse-front** | **Web 前端与交互体验负责人**（React 前端开发） | `frontend/`（React + TypeScript + Vite + Tailwind）；Sentiluna 门户首页（5 系列卡片与既定副标题/渐变色）；语言切换（`zh-CN`/`en-US`）与黑白主题切换；登录/注册/通行票兑换界面；Muse 角色底档管理页（上传肖像、录音/上传参考音频、授权朗读验证流程）；语音直通工作台（麦克风采集、实时音画播放、打断按钮、可选字幕、AI 标识、弱网 MP4 播放兜底）；移动端竖屏适配 | 不直接调用模型 Worker 端口（只连后端 API/WS）；不擅自改后端接口路径；不写后端业务逻辑 | `frontend/` |
| **Muse-PR** | **代码审查与质量/安全守门员**（独立 Reviewer / QA Gatekeeper） | 审查所有交付合并到主干的代码变更（diff、契约一致性、目录越权、安全、数据库规范、测试）；运行单元/集成/E2E 检查；输出明确的 `APPROVE` 或 `REQUEST_CHANGES`（必须给出文件路径、行号/位置、原因与修改要求）；编写 `reviews/` 与 `tests/e2e/` 下的审查脚本与测试 | **不直接修改他人的业务生产代码**（只提审查意见，由原作者改）；不做无原则放水审查；不替代 captain 做业务方向决策 | `reviews/`、`tests/e2e/` |

### captain 与 PR 的审查分工（防止两个人互相扯皮）
- **Muse-PR 先审代码质量与安全**：目录越权修改、密钥/大文件入库、异步阻塞、越权访问（IDOR）、接口契约一致性、数据库命名规范、测试是否通过。拿到 Muse-PR 的 `APPROVE` 后，任务才进入 captain 验收队列。
- **Muse-captain 再审业务目标与集成效果**：功能是否满足 PRD + 模型覆盖说明、跨模块联调是否跑通、里程碑是否达成。安全与密钥问题（如提交 `.env`、API Key、用户越权读取录音）属于 **Muse-PR 一票否决项**，captain 不得强行放行。

---

## 2. 目录归属与防互踩铁律（极其重要，违者打回）

### 2.1 共享工作目录与 Git 规则
> 所有 Agent 先执行 `git rev-parse --show-toplevel` 与 `git status` 判断自己是否与其他 Agent 共享同一个物理目录。

1. **如果 5 个 Agent 共享同一个目录 `D:\Sentiluna\Muse\Muse-v0.1`**：
   - **严禁任何人执行 `git checkout -b`、`git switch` 切换分支**（否则会把别人正在写的文件瞬间切走）！全员在同一分支（建议 `main` 或 captain 建立的 `develop`）上工作。
   - 提交代码时**只能 `git add <你自己独占的目录>`**，严禁 `git add .`、`git add -A` 或 `git commit -a`（会把别人写了一半的代码卷进你的提交）。
   - 每次 commit 前在 herdr 或本地锁文件 `.git/muse-git.lock`（用 Python 原子创建/删除）做互斥，避免同时 git 写索引冲突。
2. **如果各 Agent 位于不同的 git worktree**（路径不同）：
   - 各自使用分支 `feat/model`、`feat/backend`、`feat/frontend`、`feat/infra`，完成后把 commit hash 发给 `Muse-PR` 审查；审查通过后由 `Muse-captain`（或按 captain 指定流程）合并到主干。不要在共享主目录直接切分支。
3. **目录边界硬规则**：
   - 只能写自己表格里拥有的目录。需要改别人的目录时，必须通过 herdr 给对应负责人发「变更请求」说明原因与具体文件，由负责人修改。
   - 跨模块公共约定全部放进 `contracts/` 或根目录配置文件，由指定负责人统一修改。

### 2.2 固定目录结构

```text
D:\Sentiluna\Muse\Muse-v0.1\
├─ article/              # 用户提供的参考资料（全员只读！不含密钥与权重）
├─ contracts/            # 接口契约（OpenAPI、WebSocket 消息协议 JSON Schema、事件枚举；Muse-back 写，改动须 captain 批准）
├─ docs/                 # 架构与里程碑文档、验收记录（Muse-captain 写）
├─ infra/                # docker-compose.yml、Nginx 配置、部署脚本（Muse-captain 写）
├─ backend/              # FastAPI 业务后端（Muse-back 独占；含自己的 .venv、README.md、tests/）
├─ frontend/             # React 前端（Muse-front 独占；含 package.json、自己的 README.md）
├─ gpu_workers/          # 模型推理服务与下载/预热/基准脚本（Muse-model 独占；含独立模型 .venv、README.md、tests/）
├─ reviews/              # PR 审查报告与审查脚本（Muse-PR 独占）
└─ tests/e2e/            # 跨模块端到端测试（Muse-PR 独占）
```

---

## 3. herdr 通信规则（防刷屏、防死循环、防丢消息）

1. **先确认环境与语法**：启动后先运行 `herdr agent --help`、`herdr agent list`（若提示无该子命令则运行 `herdr --help`）确认本机安装的 herdr 版本支持的提示/发消息命令格式，并找到自己及队友的精确 agent 名称/pane ID（优先匹配 `Muse-captain` 等角色名）。环境变量 `HERDR_WORKSPACE_ID`、`HERDR_PANE_ID` 可用于自我识别。**不要臆造本机 herdr 不支持的 flag**。
2. **消息纪律**：
   - Agent 之间互相可见，**只在「接单确认、里程碑完成、接口变更申请、Review 请求/结果、阻塞求助」五个节点发消息**，不要每秒汇报进度或互相寒暄刷屏，禁止给正在 `working` 状态的队友连续发送长 prompt 打断其工作（先看 `herdr agent list` 或状态，优先用非阻塞通知或写入交接文件）。
   - **长内容一律写文件、消息只传路径**：任务说明、审查报告、测试报告先写入磁盘（如 `reviews/` 下的审查报告或自己目录下的交付报告），再通过 herdr 发送一条短消息告知对方：「任务 ID + 状态 + 报告文件相对路径 + commit hash（如有）」。对方收到后用读文件工具自行读取完整内容。
3. **统一任务消息格式**（文本消息头部带上）：
   - 派单：`[TASK] id=MUSE-xxx from=Muse-captain to=<角色名> priority=P0|P1 spec=<文件路径> deadline_note=<里程碑>`
   - 完成汇报：`[DONE] id=MUSE-xxx from=<角色名> report=<交付报告相对路径> tests=<测试命令及结果摘要> changed=<修改目录范围>`
   - 打回/审查：`[REVIEW] id=MUSE-xxx result=APPROVE|REQUEST_CHANGES report=<reviews/报告路径> summary=<一句话>`
   - 求助阻塞：`[BLOCKED] id=MUSE-xxx from=<角色名> to=Muse-captain reason=<一句话原因> need=<需要什么>`
4. **完成门控**：「做完了」不能只看 Agent 口头说 done。必须有：① 文件确实写入指定目录；② 对应测试或启动命令实际跑过并附输出摘要；③ 跨模块交付必须经过 `Muse-PR` 审查（`APPROVE`）+ `Muse-captain` 集成验收。

---

## 4. 技术栈与端口冻结（v0.1 开发期统一，不得私自更换）

| 项 | 统一约定 |
| --- | --- |
| 后端 | Python 3.12 + FastAPI（全 `async def` 内禁止阻塞同步调用；HTTP 用 `httpx.AsyncClient`；DB 用 SQLAlchemy 2.0 async + asyncpg；迁移用 Alembic） |
| 数据库与缓存 | PostgreSQL 16（开发端口 `5432`）；两个 Redis 实例：`Redis-Q`（队列/锁，端口 `6380`）与 `Redis-C`（缓存/PubSub，端口 `6381`）——故意避开 6379 防本机已有 Redis 冲突 |
| 前端 | React + TypeScript + Vite + Tailwind CSS（Vite dev 端口 `5173`，配置 dev proxy 将 `/api` 与 `/ws` 代理到 `127.0.0.1:8000`） |
| 后端 API | REST 前缀 `/api/v1`（监听 `127.0.0.1:8000`）；WebSocket 路径 `/ws/v1/sessions/{session_id}`；健康检查 `GET /api/v1/health` |
| 模型服务（Muse-model 提供，后端内部调用） | ⑤ llama.cpp-omni server：`127.0.0.1:18090`；④/会话桥接推理服务（封装 ④ 并对接 ⑤ 语音流）：`127.0.0.1:18091`，提供 `GET /health/ready`、`POST /v1/sessions`（建会话预热肖像与音色）、`WS /v1/sessions/{worker_session_id}/stream`（内部流）与 `POST /v1/verify-consent` 或按契约实现的授权核验支持接口。前端绝不直连 `18090/18091` |
| 文件存储 | v0.1 本地开发存仓库外目录（如 `D:\Sentiluna\data\uploads` 与 `outputs`，由 `.env` 配置 `STORAGE_ROOT`），后端鉴权后提供受控访问接口；不在代码里硬编码绝对路径，不入 git |

### 数据库命名硬约束（引自 PRD Ch15.1，Muse-PR 必查）
- 表名：小写复数 `snake_case`；主键统一 `id`（UUID），外键 `<单数>_id`。
- 布尔字段必须 `is_` 开头（如 `is_unlimited_quota`、`is_voice_consent_verified`、`is_guest_allowed`、`is_download_allowed`）；时间戳以 `_at` 结尾（`created_at`、`redeem_deadline_at`），时长带单位后缀 `_ms` / `_hours`。
- 枚举用 `VARCHAR(32)` + `CHECK`（不用 PG 原生 ENUM），类型列命名 `*_type`，状态列 `status` 或 `*_status`（如 `ops_status`）。
- 约束/索引前缀：`pk_`、`fk_`、`uk_`、`ck_`、`idx_`。错误码用业务域前缀（如 `AUTH_`、`PASS_`、`MODEL_`、`QUEUE_`、`CONSENT_`），不要用 `CODE_`。

---

## 5. v0.1 核心接口契约（三方按此并行开发）

### 5.1 角色底档与会话 REST 接口（前缀 `/api/v1`）

| 方法 | 路径 | 说明 | 鉴权与权限 |
| --- | --- | --- | --- |
| GET | `/models` | 返回门户模型列表（含 Muse-v0.1 模型项、`access_type`、`status`） | 公开或按模型权限 |
| POST | `/auth/register`、`/auth/login`、`/auth/refresh` | 登录注册与 JWT | 公开（加限流） |
| GET / POST | `/persona-profiles` | 查询本人角色底档列表 / 创建角色底档（multipart 上传 `portrait_file` 与 `ref_audio_file`、名称 `name`） | 登录用户；返回 `id` 与 `is_voice_consent_verified` |
| GET / DELETE | `/persona-profiles/{id}` | 查看/删除本人角色底档（他人访问返回 404/403） | 登录 + 所有者校验 |
| POST | `/persona-profiles/{id}/voice-consent/start` | 生成随机授权挑战句（含随机 4 位数字），返回 `challenge_id`、`challenge_text` | 登录 + 所有者校验 |
| POST | `/persona-profiles/{id}/voice-consent/verify` | 提交朗读音频文件 + `challenge_id`，后端 ASR 比对数字与文本，通过后设 `is_voice_consent_verified=true` | 登录 + 所有者校验 |
| POST | `/sessions` | 创建会话：body `{"persona_profile_id":"...","interaction_mode":"voice_direct","delivery_type":"realtime_stream 或 turn_mp4","locale":"zh-CN"}`；服务端检查权限与配额，**若开启音色克隆（默认）而 `is_voice_consent_verified=false`，返回 403 错误码 `CONSENT_NOT_VERIFIED`** | 登录（若开放访客体验免克隆模型则按 `is_guest_allowed`） |
| POST | `/sessions/{id}/turn-mp4` | 非流式保底档：multipart 上传一段用户聊天音频，同步/异步返回 `{reply_text, audio_url, video_mp4_url, duration_ms}` | 会话所有者；走配额扣减 |
| GET | `/admin/models` / PATCH `/admin/models/{id}` | 管理员查看/修改模型上下线、`access_type`、引擎参数配置 | 仅 `admin` 角色 |

### 5.2 实时流式 WebSocket 协议（`/ws/v1/sessions/{session_id}`）——三方必须严格一致

**连接鉴权**：连接 URL 支持查询参数 `?token=<access_token>`（或首条 JSON 认证消息，二选一写入 `contracts/`，统一采用查询参数 `token` + 过期时间校验），非会话所有者连接直接关闭（close code `4403`）。

**为什么 v0.1 用 WebSocket 二进制帧而不是直接上 WebRTC**：WebRTC 跨 NAT 必须配置 STUN/TURN 服务器，第一个冲刺阶段容易卡在媒体穿透上；单条 WebSocket 走 TCP 传输音频 PCM + JPEG 帧，局域网/普通网络下延迟足够低且**无需 coturn**，前后端模型三方十几行代码就能跑通。后续公网低延迟再升级 WebRTC。

**帧格式**：
1. **文本帧**：UTF-8 JSON，必含 `"type"` 字段。
2. **二进制帧**：固定 **12 字节头 + 负载**（采用 **Big-Endian 网络字节序**，Python 用 `struct.pack('>B3xQ', frame_type, timestamp_ms)`，JS 用 `DataView.getUint8(0)` 与 `getBigUint64(4, false)` 读取）：
   - 偏移 `0`（1 字节）：`frame_type`：`0x01` = 客户端上行用户语音 PCM；`0x02` = 服务端下行回复语音 PCM；`0x03` = 服务端下行 JPEG 视频帧。
   - 偏移 `1..3`（3 字节）：保留 `0x00`。
   - 偏移 `4..11`（8 字节，`uint64`）：`timestamp_ms`（该帧相对会话开始的时间戳毫秒，用于前端音视频对齐播放）。
   - 偏移 `12..`：负载数据。`0x01/0x02` 负载为 `pcm_s16le`（16kHz 单声道，每 20ms = 640 字节）；`0x03` 负载为 JPEG 图片字节（512×512）。

**JSON 控制/事件消息（`type` 枚举）**：

| 方向 | `type` | 字段 | 说明 |
| --- | --- | --- | --- |
| C → S | `session.start` | `persona_profile_id`（可缺省沿用会话创建值）、`sample_rate: 16000` | 初始化完成后服务端回 `session.ready` |
| C → S | `session.interrupt` | `reason`（可选 `"user_barge_in"`） | 用户点击打断或前端检测插话，要求停止当前回复 |
| C → S | `session.ping` | `client_time_ms` | 心跳保活，服务端回 `session.pong` |
| S → C | `session.ready` | `session_id` | 会话可开始推音频 |
| S → C | `reply.start` | `reply_id` | 新一轮数字人回复开始（前端清空上一轮未播队列或平滑切换） |
| S → C | `reply.text_delta` | `reply_id`、`delta`、`is_final` | **只读旁路字幕**，前端可不展示或选择性展示 |
| S → C | `reply.interrupted` | `reply_id` | 确认已打断，停止当前音频与画面队列 |
| S → C | `reply.done` | `reply_id`、`audio_duration_ms` | 本轮回复完成 |
| S → C | `error` | `code`、`message` | 业务/模型错误（如 `CONSENT_NOT_VERIFIED`、`QUEUE_BUSY`、`MODEL_UNAVAILABLE`） |

**前端播放同步规则**：以后端下发的回复音频 `timestamp_ms` / 播放时钟为主时钟，把 `0x03` 帧绘制到 `<canvas>`（用 `createImageBitmap` 避免阻塞主线程），音频用 Web Audio API 按序调度播放；收到 `reply.interrupted` 或新的 `reply.start` 时立即清空未播音频 buffer 与待渲染帧队列。

---

## 6. 开发里程碑与验收顺序（Muse-captain 按此派单）

| 里程碑 | 目标 | 各角色交付物 | 验收标准（Muse-PR + Muse-captain 共同把关） |
| --- | --- | --- | --- |
| **M0：地基与契约冻结** | 目录骨架、契约冻结、环境打通 | captain 建好根配置与目录、写任务总表；back 起草 `contracts/openapi.yaml` 与 WS 契约（经 captain 批准后冻结）+ `backend/` 可启动返回 `/api/v1/health`；front 起 `frontend/` 骨架与主题/i18n；model 给出模型下载清单与环境探测报告（确认原生 Windows 还是 WSL2、Python/CUDA 版本、显卡可用性） | `Muse-PR` 检查无越权文件、无密钥入库、契约三方一致；back 健康检查 200，front `npm run build` 通过 |
| **M1：门户与角色底档 CRUD** | 用户能登录、看门户、传肖像和参考录音并过授权核验 | back 实现认证、模型列表、角色底档 CRUD 与朗读授权核验（可先接本地 Whisper/FunASR 或 CPU 推理）；front 实现对应页面 + Mock 联调后切真实 API；PR 写接口测试 | 用户隔离测试通过（A 拿不到 B 的录音）；未过授权创建克隆会话返回 `CONSENT_NOT_VERIFIED` |
| **M2：模型引擎单机跑通（保底 MP4）** | 2×3090 上 ⑤+④ 独立常驻服务跑通一轮「用户语音 → 克隆语音 → 肖像说话 MP4」 | model 交付 `gpu_workers/` 常驻服务（GPU0 ⑤、GPU1 ④）、预热健康检查、一键下载/启动说明与实测显存/RTF 报告；back 打通 `POST /sessions` 与 `/turn-mp4` 落盘返回 URL；front 在 Muse 页可录音上传并播放返回的 MP4 | 实测跑通 ≥3 轮不同测试音频；确认音色接近参考录音、口型跟随、身份不漂；显存两卡均在 24GB 内；PR 审查通过 |
| **M3：实时流式语音直通联调** | 浏览器通过 WS 与 2×3090 实时对话 | model 提供流式 WS 输出与打断支持；back 完成 `/ws/v1/sessions/{id}` 双向转发、会话亲和、打断透传与只读字幕事件；front 完成 `<canvas>` + Web Audio 同步播放、麦克风推流、打断交互、字幕开关、移动端竖屏适配 | 连续对话 ≥3 轮无明显音画越播越偏；点打断后 1 秒内停止当前回复；PR 审查异步阻塞与资源释放（关闭 WS 后显存会话状态释放）通过 |
| **M4：门户完整度与上线准备检查** | 语言/黑白切换、通行票权限/兑换核心、管理员模型管理、AI 水印与非商用标识 | back/front 补齐 PRD 核心门户项（管理员配置模型 `access_type` 与上下线、非商用声明、AI 标识）；PR 跑 `tests/e2e/` 全量测试并出具审查报告；captain 汇总验收文档 | `Muse-PR` 出具最终 `APPROVE` 报告；captain 向用户演示完整流程并提供启动命令清单 |
