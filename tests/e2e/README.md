# tests/e2e —— Muse-PR 独立端到端测试

归属：Muse-PR。跨模块自动化测试目录，不修改任何业务生产代码。

## 运行

```bash
# 仓库根目录；需先启动 backend(127.0.0.1:8000) 与 consent ASR(127.0.0.1:18091)
backend/.venv/Scripts/python.exe -m pytest tests/e2e -q -o addopts=""
```

- 环境变量：`MUSE_E2E_BASE_URL`（默认 `http://127.0.0.1:8000`）、`MUSE_E2E_ASR_URL`（默认 `http://127.0.0.1:18091`）。
- 测试使用随机邮箱注册临时普通用户（每次运行 2 个账号，受注册限流 10/min 约束，若触发 429 跳过并提示稍后重跑）；不写入真实密钥；不写入 `article/`。
- 授权核验真实验证需要 Windows 中文 SAPI 语音（Huihui/Yaoyao/Kangkang）+ ASR 服务就绪；不满足时该 fixture 自动 `skip`。

## 里程碑对应

| 里程碑 | 测试文件 | 覆盖 |
| --- | --- | --- |
| M0 | （静态/契约校验见 backend/tests 与 reviews/static_check.py） | 契约、health、构建 |
| M1 | `conftest.py` + `test_m1_api.py` | 注册/me/非法 token、`/models` 冻结契约字段、底档 multipart 上传（魔术字节/伪造 MIME/截断）、媒体 200/206/416/`?token=`、IDOR 隔离（底档/媒体/授权/会话均 404/401）、未核验 `CONSENT_NOT_VERIFIED`、`cascade` `MODEL_UNSUPPORTED_MODE`、真实 ASR 授权核验闭环（SAPI 朗读→18091→verify）+ 挑战一次性/重放/旧挑战失效/4 位码 1000–9999、会话创建 `SessionCreated` 字段、删除底档回归（关联会话时不得 500） |
| M2 | `test_m2_turn_mp4.py`（计划） | `POST /sessions/{id}/turn-mp4` 返回结构与媒体鉴权、AI 标识、`is_download_allowed` 默认 false |
| M3 | `test_m3_ws_protocol.py`（计划） | WS 鉴权 4403、`session.start`→`session.ready`、12 字节大端头二进制帧、`reply.text_delta` 只读旁路、`session.interrupt`→`reply.interrupted`、心跳 |
| M4 | `test_m4_portal_admin.py`（计划） | 通行票权限/兑换、管理员模型上下线、i18n/主题、非商用与 AI 标识、UAT-21/UAT-32 回归 |

## M4 测试（已落盘）

- `test_m4_passes.py`（需 admin 凭据：`MUSE_E2E_ADMIN_EMAIL/PASSWORD` 或根 `.env` `BOOTSTRAP_ADMIN_*`；DB 校验用根 `.env` `BACKEND_DATABASE_URL`）：
  - 公开 `/models` 5 系列 released/free/AI 标识/无支付端点
  - passes 未登录 401 `PASS_LOGIN_REQUIRED`、preview 严格 8 字段且不泄露 batch/note/明文/计数、admin 列表仅掩码、DB 仅 SHA-256 hash
  - 潮汐票缺时长/越界应用层 400/422、默认 unlimited/并发 3、涌浪默认 168h/并发 1、scope/targets 一致性
  - 兑换幂等重放（同 entitlement id）、重复激活 409、账户摘要资格卡不重复
  - 过期 410、名额耗尽 409、已激活 409
  - 5 并发不同 key → `[200,409,409,409,409]` 无 500；5 并发同 key → 5×200 同一资格 1 false+4 replayed
- `test_m4_access_admin.py`：
  - `/admin/*` 401/403/admin 200；仅 reason 400、非法枚举 422、未知模型 404、no-op 不写审计；PATCH 后 audit_logs before/after/reason/admin 校验
  - `canAccess`：pass_required 无资格 403 `PASS_REQUIRED`；双资格（20/50 日额度，当日 used=20）取最高放行；DB 置过期后立即 403 `ENTITLEMENT_EXPIRED` 且 summary 卡片 expired
  - unrestricted 持票者在 mirror-rivus 置 draft 时 `/models` 与 preview 均不泄露该模型
  - 系列订阅幂等/locale 更新/无 token 泄露/404/422；账户摘要 A/B 隔离
- 注意：pass 端点限流为每账号 5 次/分钟（preview+redeem 共享），本测试集为不同场景分配独立用户（a/b/c/d/e/f/g）；注册限流 10/min/IP，若同一分钟重复运行可能 `skip` 提示稍后重跑。测试会通过 admin PATCH 修改测试模型字段并在 `finally` 恢复，请勿对生产环境运行；仅用于本地/预发共享库联调。

## M5 / M2 测试（已落盘）

- **注册流程变更（v0.3.0）**：`conftest.register_user` 现先调用 `POST /auth/email-code`（purpose=register），再通过 Redis-C `email_code:code:register:<email>` 的 HMAC-SHA256 值在内存中匹配 1000–9999 恢复验证码（`recover_email_code`，不打印 code/secret），随后携带 `email_code` 注册。需本地 `.env` 的 `REDIS_C_URL` 与 `JWT_SECRET_KEY`（测试仅读取、不输出）。email-code 每 IP 20/h 限流，重复运行测试集可能 `skip` 提示稍后重跑。
- `test_m5_auth_codes.py`：email-code 响应结构/Redis 64-hex HMAC 存储与 TTL/60s 冷却 429+Retry-After、缺失 email_code 422、找回密码完整流程（弱密码 422 不消耗 code、错误码 400 AUTH_CODE_INVALID、成功后旧密码 401/新密码 200/旧 refresh 401/重放失败）、防枚举（已注册/未注册 reset 响应一致、错误码与 message 一致）、5 次错误尝试作废。
- `test_m5_pass_applications.py`：申请提交字段/系列白名单去重/重复 pending 409/me 隔离/admin 列表权限；account 模式 approve（无明文响应、Fernet 密文落库可解密、audit 无明文、本人 pass-grants/summary 见明文、他人 IDOR 不可见、redeem 后 claimed 且明文消失）；email 模式 approve（emailed_at 非空、响应/个人中心无明文）；同申请并发 approve 只成功一次；同 pass 并发审批两申请只成功一次；已发放 pass 再审 409 PASS_GRANT_UNAVAILABLE；reject 必填原因/审计/非 pending 409。
- **M2 bridge 降级**：`POST /sessions` 在 M2 起会调用模型 bridge；bridge 未部署时按契约返回 `503 MODEL_UNAVAILABLE`。`conftest.require_session_created_or_skip` 使依赖真实会话创建的 M1/M4 e2e 在无 bridge 时 skip（bridge 就绪后自动恢复 201 断言；M2 链路另有 backend/tests + `m2_turn_smoke.py` 覆盖）。
