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
