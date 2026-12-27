# MUSE-M1-02 Muse-front：门户首页、登录注册、角色底档与授权核验页面（接真实 API）

- 里程碑：M1，优先级 P0
- 独占目录：`frontend/`
- 依据：契约规范 §5.1、§6 M1 行；PRD Ch2/Ch3/Ch5/Ch6/Ch7

## 交付物

1. **门户首页（真实或 Mock 接口）**：5 系列 Tab（Mirror/Muse/Mind/Sense/World）与定稿副标题、系列主题色平滑过渡、流光球（Mood Orb）按 PRD §2.6 参数、移动端竖屏适配。
2. **登录/注册/刷新**：`/login`、`/register` 对接 `/api/v1/auth/*`；401 自动 refresh 重试一次；错误码 `AUTH_*` 本地化文案（zh-CN/en-US）。
3. **Muse 页角色底档管理**：
   - 创建表单：名称 + 上传肖像（图片预览与大小/类型校验）+ 上传或录制参考音频（3～15 秒提示）。
   - 列表/查看/删除（删除二次确认，明确将级联删除文件）。
   - 底档卡片显示 `is_voice_consent_verified` 状态徽标。
4. **授权核验流程页/弹窗**：
   - 调 `/voice-consent/start` 展示授权句（随机 4 位数字醒目、等宽字体 JetBrains Mono）。
   - 浏览器录音（MediaRecorder 或 Web Audio 采集 16kHz，按后端接受格式上传）→ `/voice-consent/verify`；成功/失败/重试/挑战过期提示明确。
   - 未核验时禁止开始“音色克隆”会话，按钮禁用并说明原因。
5. **接口层切换**：`VITE_USE_MOCK=false` 时全部走真实后端（Vite proxy），Mock 字段与冻结契约 v0.1.0 严格一致；`lib/api` 统一错误信封解析（`code`/`message`/`trace_id`）。
6. 单元测试（vitest）与 `npm run build` 通过；`frontend/reports/M1-front.md` 交付报告（含端点对接清单、测试与构建输出、截图路径、commit）。

## 约束

- 只在 `frontend/` 写文件；不直连 18090/18091，只连后端 `/api` 与 `/ws`。
- 美学红线：无 emoji 图标、无渐变按钮、无霓虹赛博风；所有文案走 i18n。
- 提交前拿 `frontend/.git-lock`；只 `git add frontend/`。
