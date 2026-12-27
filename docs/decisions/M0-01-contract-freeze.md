# 决策记录：MUSE-M0-01 契约冻结 v0.1.0

- 日期：2026-12-27
- 决策人：Muse-captain
- 审查：Muse-PR `reviews/M0-01-contract-preview.md` -> APPROVE（commit 57e0192）

## 决定

1. 批准 `contracts/` 冻结为 **v0.1.0**：
   - `contracts/openapi.yaml`（OpenAPI 3.1）
   - `contracts/ws-protocol.md`
   - `contracts/ws-messages.schema.json`
   - `contracts/CHANGELOG.md`
2. 冻结前清理（方案 A）：移除 CTEG 时代枚举值 —— `render_mode` 仅 `video_mp4`；`output_video_mode` 仅 `2d_video` / `null`；`output_modalities` 移除 `avatar_params`。
3. `session.pong` 已补齐（10 类 JSON 消息），`client_time_ms` 回显语义。
4. 冻结后任何契约变更须：Muse-back 提申请 -> Muse-PR 一致性检查 -> Muse-captain 书面批准 -> 记录 `contracts/CHANGELOG.md`。

## 后续待办

- M1 补 `contracts/internal-model-api.md`（18091 内部模型服务契约），由 Muse-back 起草、Muse-model 确认，同样走审批。
- 数据库引擎选型变更：人类用户指示改用 MySQL + 用户服务器，待连接信息确认后由 captain 更新架构记录与 `.env.example`；REST/WS 契约字段不受此变更影响。
