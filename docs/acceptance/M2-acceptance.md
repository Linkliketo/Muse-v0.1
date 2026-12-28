# M2 验收记录（GPU 模型服务上真机 + turn_mp4 保底链路打通）

- 验收人：Muse-captain
- 日期：2026-12-28
- 结论：**M2 通过**（turn_mp4 真实推理链路已在线上 `https://sentiluna.linkling.cn` 可用）

## 依据

- Muse-PR：`reviews/M2-01-model-review.md`（模型侧 APPROVE，commit c8a1900/7eeecc8）、`reviews/M2-02-review.md`（后端 turn-mp4 / 前端 Studio APPROVE）。
- 后端真实联调：`backend/reports/M2-integration.md`（commit 3f46348）——本地真实栈与线上 `sentiluna.linkling.cn` 两处均 PASS（session 201 → turn 200 → media 200；未登录媒体 401；`?token`+Range 206）。
- Captain 独立线上复核（服务器 127.0.0.1:18100，与公开域名同一后端）：
  - 账号 `front-demo@example.com` 登录 200；已验证底档「M2 线上验收角色」`4584df7d-c63d-4e77-a361-878995a9a814`；
  - `POST /sessions`（muse-rivus / turn_mp4）-> 201；
  - `POST /sessions/{id}/turn-mp4` -> **200，6.6s**，`reply_text` 正常（"你好，我是你的智能语音助手，有什么我可以帮你的吗？"），返回 `audio_url` 与 `video_mp4_url`。
  - 链路健康：阿里云 `127.0.0.1:18092/health/ready` 200（session_bridge / SoulX-FlashHead-Lite / GPU1 / vram 6264MB）；阿里云 18091（CPU ASR）ready；本机 18092/18091 ready。

## 交付与部署

- 模型侧（Muse-model，`gpu_workers/`）：`llama.cpp-omni`（OpenBMB a64932ec，GPU0，127.0.0.1:18090，Q4_K_M，n_ctx 8192）+ `session_bridge`（SoulX-FlashHead Lite，GPU1，127.0.0.1:18091，warmup 1042ms）常驻于 node-3（2×RTX3090）；权重 15.9GiB 存 `/data/users/lsc/Muse/models`；修复损坏的 Q4_K_M sha256 后重下校验一致；FlashHead 使用 torch 2.6.0+cu118 / xfuser 0.4.3 / av 14.2.0 兼容驱动 535 + glibc 2.17；3 轮真机 turn-mp4 200（512×512@25fps H.264+AAC，14.8/6.1/21.7s）。运维脚本无 sudo/未动他人进程；无连接信息/密钥/权重入库。
- 后端（Muse-back，commit 3e72c79）：`POST /sessions/{id}/turn-mp4` 真实调用 bridge、MP4/音频落盘 OUTPUT_DIR、媒体鉴权与 Range、配额结算；`MODEL_ASR_BASE_URL`（18091）与 `MODEL_BRIDGE_BASE_URL`（18092）分离；bridge 不可用 503 `MODEL_UNAVAILABLE` 优雅降级；内部契约 `contracts/internal-model-api.md` v0.2-M2 冻结。
- 前端（Muse-front，commit f0ccd14 + b52f3ae + 5b37a53）：Studio `/studio/:series` 按轮录音/上传 → 播放带音轨 `<video controls playsInline>`、AI 生成标识与非商用声明、下载控制、离线降级提示。
- 网络隧道：阿里云 127.0.0.1:18092（反向隧道 → 本机 → 跳板机 → node-3 18091 bridge）、18091（反向隧道 → 本机 CPU ASR 18091）；本机 18092（`-L` → node-3 18091）。

## 使用方式（给用户）

- 打开 `https://sentiluna.linkling.cn`，登录 `front-demo@example.com` / `MuseDemo2026!`，进入 Muse 系列「立即体验」→ 选底档「M2 线上验收角色」→ 工作台「按轮生成视频（MP4）」录音/上传 → 等待约 6–30 秒查看带音轨视频。
- 当前仅按轮 `turn_mp4` 链路；实时流式 WS（M3）尚未实现；Mirror/Mind/Sense/World 为占位系列（显示待接入）。

## 遗留（P2，不阻塞）

- 模型侧 7 条 P2（下载 sha256 强制校验、bridge 离线单测、文件清理/锁竞态、ffmpeg 超时、异常通用化等）。
- 隧道依赖本机常驻；长期稳定部署方式后续优化（例如将 bridge 暴露方案改为内网可路由网关或部署后端到校园侧）。
