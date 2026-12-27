# tests/e2e —— Muse-PR 独立端到端测试

归属：Muse-PR。跨模块自动化测试目录，不修改任何业务生产代码。

## 约定

- 运行方式：在仓库根目录执行 `pytest tests/e2e -v`（需要 `httpx`、`pytest`，WS 测试需要 `websockets`）。
- 通过环境变量 `MUSE_E2E_BASE_URL`（默认 `http://127.0.0.1:8000`）、`MUSE_E2E_WS_URL`（默认 `ws://127.0.0.1:8000`）指向被测后端；不硬编码真实密钥。
- 测试数据使用随机邮箱与临时上传文件，自动清理；不写入 `article/`。
- 任何跨模块合并或里程碑标记前，必须同时存在 `reviews/` 下的 `APPROVE` 报告与本目录测试通过记录。

## 里程碑对应

| 里程碑 | 测试文件（计划） | 覆盖 |
| --- | --- | --- |
| M0 | `test_contract_static.py` | 契约文件可解析、WS 帧头编码/解码、无 CTEG 强制项、前端无直连 18090/18091 |
| M1 | `test_m1_auth_profiles.py` | 注册登录、角色底档上传、授权挑战 start/verify、IDOR（A 访问 B 的底档/录音返回 403/404）、未核验 `CONSENT_NOT_VERIFIED`、admin 鉴权、`/models` |
| M2 | `test_m2_turn_mp4.py` | `POST /sessions`、`POST /sessions/{id}/turn-mp4` 返回结构与媒体鉴权、AI 标识、`is_download_allowed` 默认 false |
| M3 | `test_m3_ws_protocol.py` | WS 鉴权（错误 token/非所有者 4403）、`session.start`→`session.ready`、12 字节大端头二进制帧、`reply.text_delta` 只读旁路、`session.interrupt`→`reply.interrupted`、心跳 |
| M4 | `test_m4_portal_admin.py` | 通行票权限/兑换、管理员模型上下线、i18n/主题、非商用与 AI 标识、UAT-21/UAT-32 回归 |
