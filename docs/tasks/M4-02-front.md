# MUSE-M4-02 Muse-front：门户完整度前端（通行票、账户、管理端、AI 标识与非商用声明）

- 里程碑：M4，优先级 P0（当前主线）
- 独占目录：`frontend/`
- 依据：PRD Ch2/Ch3/Ch5/Ch7/Ch8/Ch9/Ch14；契约规范 §6 M4 行
- 前置：Muse-back 的契约扩展 v0.2.0 经 captain 批准后接真实 API；批准前可按已冻结契约 + Mock 准备页面，不得自造字段

## 交付物

1. **通行票页面**：
   - `/redeem`（含 `?pass=...` 登录/注册后自动回跳，保留 `redirect` 参数）：输入通行票 -> `POST /passes/preview` 确认弹窗（适用模型、时长、每日额度，不显示批次/备注）-> 确认激活（前端生成 `Idempotency-Key`，请求发出后按钮 loading 置灰防双击）-> 成功展示资格有效期；错误码本地化（`PASS_LOGIN_REQUIRED`/`PASS_NOT_FOUND`/`PASS_ALREADY_REDEEMED`/`PASS_EXPIRED`/`PASS_EXHAUSTED`/`PASS_REVOKED`）。
   - 文案不出现“码”字，统一“通行票 / 输入通行票 / 潮汐票 / 涌浪票”（英文 Pass / Tide Pass / Swell Pass）；体验码类文本用等宽字体 JetBrains Mono。
2. **个人中心 `/account`**：调 `GET /account/summary`，展示用户信息、角色、资格卡列表（每张独立卡片：票种、范围、每日额度、到期时间、状态；到期显示已到期）、当日用量摘要；与 `/settings` 保持分离。
3. **设置中心 `/settings`**：语言（zh-CN/en-US）、主题（浅色/深色/跟随系统）持久化；退出登录。
4. **管理后台 `/admin/models`**（仅 admin；非 admin 403 卡片）：列表展示模型版本（系列、名称、状态、`access_type`、`is_download_allowed`、上下线）；编辑上下线状态、`access_type`（免费/需通行票开关带二次确认防误触）、`is_download_allowed`；保存后刷新列表并显示审计/结果提示；错误码本地化。
5. **管理后台 `/admin/passes`（最小实现）**：生成批次/通行票（涌浪票/潮汐票两个入口；潮汐票时长必填禁永久；range/scope 校验；生成后展示 `masked_pass` 与一次性明文 + CSV 下载 + 邀请链接 `/redeem?pass=...`）；列表显示 `masked_pass`、票种、状态、已激活/上限。
6. **AI 生成标识与非商用声明**：
   - 全局 footer/门户页显著标注“非商业科研预览（Non-commercial research preview）”。
   - 生成结果区/工作台/媒体预览处带“AI 生成 / AI-generated”可见水印或标识；`is_download_allowed=false` 时隐藏下载按钮并提示“暂不支持下载”。
   - 不接入任何真实支付/充值入口。
7. **系列详情页订阅**：`/models/:series` 邮箱订阅表单（`POST /series/{slug}/subscribe`，成功/失败 i18n 提示）。
8. **工作台降级态**：模型未接入时明确显示“模型服务待接入 / 高算力服务暂未上线”，不伪造生成结果；通行票/登录/底档/授权核验全部可用。
9. 测试：vitest 覆盖通行票流程、幂等键、管理端鉴权、i18n 文案；`npm run build` 通过且 clean build（`VITE_USE_MOCK=false`）走真实 API；更新 `frontend/reports/M4-front.md`（端点清单、build/test 输出、截图、commit）。

## 约束

- 只在 `frontend/` 写；不直连 18090/18091；同源相对路径 `/api/v1`、`/ws/v1`。
- 美学红线（PRD §2.7）、移动端竖屏 390×844 适配；无 emoji 图标。
- 提交前 `frontend/.git-lock`；只 `git add frontend/`。
