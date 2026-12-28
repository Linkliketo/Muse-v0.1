# MUSE-M5-02 Muse-front：验证码注册/找回密码、通行票申请与个人中心、管理端审核、页脚联系方式

- 里程碑：M5（用户新增需求），优先级 P0，当前主线
- 独占目录：`frontend/`
- 前置：等 Muse-back 契约 v0.3.0 经 captain 批准冻结后对齐字段；页面骨架可先按本规格准备

## 交付物

1. **注册页改造（4 位邮箱验证码）**：
   - `/register`：邮箱输入 + 「发送验证码」按钮（调 `POST /auth/email-code` purpose=register；60 秒倒计时防重复发送；4 位数字输入框用等宽字体、数字键盘 `inputMode="numeric"`、`autocomplete="one-time-code"`）；提交注册带 `email_code`。
   - 验证码错误/过期/频率限制（`AUTH_CODE_INVALID`/`AUTH_CODE_EXPIRED`/`AUTH_RATE_LIMITED`/`EMAIL_SEND_FAILED`）文案 zh-CN/en-US 完整本地化。
2. **找回密码**：
   - `/forgot-password` 页面：输入邮箱 → 调 `POST /auth/password-reset/request`（统一提示「若邮箱存在已发送验证码」）→ 输入 4 位验证码 + 新密码 → 调 `/auth/password-reset/confirm` → 成功后跳登录并提示。
   - 登录页提供「忘记密码？」入口。
3. **通行票申请**：
   - 新增 `/apply-pass`（或在 `/redeem` 旁提供「申请通行票」入口）：登录用户填写表单——联系邮箱、姓名、学校/单位、院系/部门、身份类型（学生/教师/研究者/其他）、教育资格说明（学号/工号/主页/研究方向等）、申请说明、想体验的系列（可选多选 Mirror/Muse/Mind/Sense/World）；提交 `POST /pass-applications`；提交后展示审核中状态与我的申请列表（`GET /pass-applications/me`，显示 pending/approved/rejected 与审核备注）。
   - 文案提示：审核由管理员人工完成，通过后通行票会发送至你的邮箱或发放到个人中心。表单组件遵循软质压膜浮雕/淡彩规范，移动端 390×844 友好。
4. **个人中心 `/account`**：
   - 展示被发放的通行票（`granted_passes` / `GET /account/pass-grants`）：`delivery_mode='account'` 且未激活时显示明文（等宽字体）+「去激活」按钮（调 `/passes/redeem`）；email 模式显示已发送邮箱与状态；已激活/过期显示状态。
   - 显示我的通行票申请状态与审核结果。
5. **管理端 `/admin/pass-applications`**（仅 admin；非 admin 403）：
   - 待审核/已通过/已拒绝列表，展示申请人信息、教育资格、申请说明；
   - 审核操作弹窗：通过时选择一个当前 `unused` 的通行票（从 `/admin/passes?status=unused` 拉取并选择）+ 选择发放方式（邮箱 email / 个人中心 account）+ 备注；拒绝时填写原因；
   - 操作后刷新列表并提示成功；错误码本地化。
   - 管理端导航入口加入该页面。
6. **页脚联系方式**：全站 footer 增加「联系方式」：邮箱 `link@cug.edu.cn`（mailto 链接）、电话 `17857509001`（tel 链接）、GitHub 地址 `https://github.com/Linkliketo/Muse-v0.1`；与「CUG刘袁缘课题组」、非商业科研预览声明一起展示，移动端 390×844 排版不拥挤（可换行）。
7. 测试与交付：vitest 覆盖验证码倒计时/提交/找回密码/申请表单/管理端审核/页脚链接；`npm run build` + clean build（`VITE_USE_MOCK=false`）通过；390×844 浅/深色截图；`frontend/reports/M5-front.md`（端点清单、测试与构建输出、截图、commit）。

## 约束

- 只在 `frontend/` 写文件；同源相对路径；不直连模型端口。
- 继续遵守 `docs/design/soft-emboss-design.md`（§6/§7/§8）与本轮颜色/文案规范；无 emoji 图标；文案 zh-CN/en-US 双语。
- 提交前 `frontend/.git-lock`；只 `git add frontend/`。
