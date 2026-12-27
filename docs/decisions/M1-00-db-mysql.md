# 决策记录：MUSE-M1-00 数据库改用 MySQL + 用户服务器

- 日期：2026-12-27
- 来源：人类用户直接指示（优先级高于接口契约规范 §4 的 PG16 约定）
- 状态：已决定，连接信息待用户提供

## 决定

1. 业务数据库由 PostgreSQL 16 改用 **MySQL（服务器实测 5.7.44）+ 用户自有服务器**；本地 WSL 中临时安装的 PostgreSQL 仅作为排障残留，不再作为项目依赖，团队不得写入 PG 专属 SQL。
2. 接口契约（`contracts/openapi.yaml`、`ws-protocol.md`）字段与路径不变，仅持久化实现层适配 MySQL。
3. 连接信息（服务器地址、SSH 端口/账号/密钥、MySQL 端口/库名/账号、Redis 是否同机）待用户确认后写入根 `.env`（不入 git），并更新 `.env.example`。

## MySQL 适配约束（Muse-back 执行，Muse-PR 检查）

| 项 | PG 原方案 | MySQL 适配 |
| --- | --- | --- |
| 异步驱动 | asyncpg | **aiomysql**（已选定并实现，SQLAlchemy 2.0 async，`mysql+aiomysql://`） |
| 主键 UUID | `UUID DEFAULT gen_random_uuid()` | `CHAR(36)`（ascii_bin 排序）或 `BINARY(16)`，应用侧 `uuid.uuid4()` 生成 |
| JSON 列 | JSONB | `JSON`（MySQL 5.7.8+），不依赖 JSONB 运算符 |
| 时间 | TIMESTAMPTZ | `DATETIME(6)` 存 UTC（或 `TIMESTAMP`），应用层统一 UTC，连接 init_command 设 `time_zone=+00:00` |
| 枚举 | VARCHAR(32)+CHECK | 保持 VARCHAR(32) 命名与 CHECK 声明，但 **5.7 不强制执行** -> 必须以应用层 Pydantic/服务层校验 + 唯一索引/外键兜底 |
| 字符集 | UTF8 | `utf8mb4` / `utf8mb4_0900_ai_ci` |
| 索引/约束前缀 | pk_/fk_/uk_/ck_/idx_ | 保持同样的显式命名规则 |
| 布尔 | BOOLEAN | `TINYINT(1)`，ORM 映射为 bool，列名仍 `is_*` |

- 所有值与 PRD Ch15.1 命名规范保持不变。
- Redis：若用户服务器提供 Redis，可用作 Redis-Q/Redis-C；否则本机后端起时用本地 6380/6381（本地容器方案仅在用户未提供服务器 Redis 时使用，且实现须保持可配置）。
- 禁止在任何提交文件中写入服务器密码/密钥。

## 连通结果（2026-12-27 实测）

- 服务器：`<YOUR_SERVER_IP>`（阿里云，Alibaba Cloud Linux 3，2 vCPU / 1.8GB 内存，**无 GPU**），root 通过 `~/.ssh/id_rsa` 免密登录。
- MySQL：本机已装 **MySQL 5.7.44**（监听 0.0.0.0:3306，公网安全组可达）。已建库 `muse`（utf8mb4）与用户 `muse@localhost` / `muse@127.0.0.1`（权限仅 `muse.*`），密码只写入根 `.env`。
  - 5.7 不支持强制 CHECK 约束（语法接受但不生效）→ 应用层（Pydantic/服务层）+ 唯一索引/外键保证；命名规范仍按 PRD Ch15 显式命名。
- Redis：服务器上原有 6379 实例带密码且被其他项目占用，**不复用**；已在服务器 127.0.0.1 新起两个独立实例：Redis-Q `6380`（noeviction + AOF）与 Redis-C `6381`（allkeys-lru），均带独立密码，只绑定回环。
- 访问方式：SSH 隧道（`infra/start_tunnel.ps1`），Windows 本机端口映射：
  - `127.0.0.1:13306 -> 服务器 127.0.0.1:3306`（本机 3306 已被本机 MySQL 占用，故用 13306）
  - `127.0.0.1:16380 -> 服务器 127.0.0.1:6380`
  - `127.0.0.1:16381 -> 服务器 127.0.0.1:6381`
  - 隧道当前已在运行；断线重跑 `powershell -ExecutionPolicy Bypass -File infra\start_tunnel.ps1`。
- 根 `.env` 已更新为 `mysql+aiomysql://muse:***@127.0.0.1:13306/muse?charset=utf8mb4` 与 `redis://:***@127.0.0.1:16380/0`、`16381/0`。`.env.example` 同步为占位符。
- 服务器无 GPU：2×3090 模型推理仍须另一台 GPU 主机；阿里云服务器只承担控制面（MySQL/Redis/未来后端部署）。
- 服务器内存仅 1.8GB 且已跑 Kafka/ZooKeeper/Java，**不得在服务器上跑模型或重负载任务**。
