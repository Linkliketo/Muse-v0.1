# 决策记录：MUSE-M1-00 数据库改用 MySQL + 用户服务器

- 日期：2026-12-27
- 来源：人类用户直接指示（优先级高于接口契约规范 §4 的 PG16 约定）
- 状态：已决定，连接信息待用户提供

## 决定

1. 业务数据库由 PostgreSQL 16 改用 **MySQL（8.x）+ 用户自有服务器**；本地 WSL 中临时安装的 PostgreSQL 仅作为排障残留，不再作为项目依赖，团队不得写入 PG 专属 SQL。
2. 接口契约（`contracts/openapi.yaml`、`ws-protocol.md`）字段与路径不变，仅持久化实现层适配 MySQL。
3. 连接信息（服务器地址、SSH 端口/账号/密钥、MySQL 端口/库名/账号、Redis 是否同机）待用户确认后写入根 `.env`（不入 git），并更新 `.env.example`。

## MySQL 适配约束（Muse-back 执行，Muse-PR 检查）

| 项 | PG 原方案 | MySQL 适配 |
| --- | --- | --- |
| 异步驱动 | asyncpg | asyncmy（SQLAlchemy 2.0 async，`mysql+asyncmy://`） |
| 主键 UUID | `UUID DEFAULT gen_random_uuid()` | `CHAR(36)`（ascii_bin 排序）或 `BINARY(16)`，应用侧 `uuid.uuid4()` 生成 |
| JSON 列 | JSONB | `JSON`（MySQL 8），不依赖 JSONB 运算符 |
| 时间 | TIMESTAMPTZ | `DATETIME(6)` 存 UTC（或 `TIMESTAMP`），应用层统一 UTC |
| 枚举 | VARCHAR(32)+CHECK | 保持 VARCHAR(32)+CHECK（MySQL 8.0.16+ 强制执行） |
| 字符集 | UTF8 | `utf8mb4` / `utf8mb4_0900_ai_ci` |
| 索引/约束前缀 | pk_/fk_/uk_/ck_/idx_ | 保持同样的显式命名规则 |
| 布尔 | BOOLEAN | `TINYINT(1)`，ORM 映射为 bool，列名仍 `is_*` |

- 所有值与 PRD Ch15.1 命名规范保持不变。
- Redis：若用户服务器提供 Redis，可用作 Redis-Q/Redis-C；否则本机后端起时用本地 6380/6381（本地容器方案仅在用户未提供服务器 Redis 时使用，且实现须保持可配置）。
- 禁止在任何提交文件中写入服务器密码/密钥。
