# MUSE-M1-03 Muse-model：授权核验 CPU ASR 服务 + 内部模型接口对齐

- 里程碑：M1，优先级 P0
- 独占目录：`gpu_workers/`
- 依据：契约规范 §4、§5.2、§6 M1 行；模型覆盖说明 §2.1（P0 授权文本核验必须有）

## 背景

当前工作机无 NVIDIA GPU，M2 真机推理待用户提供 2×3090 环境。但 M1 的“朗读授权句核验”需要一份可用的 ASR，可先用 CPU 轻量模型落地，使 M1 端到端闭环不阻塞。

## 交付物

1. **常驻 CPU ASR 服务**（`gpu_workers/` 下独立进程，先跑在 `127.0.0.1:18091`，与后续 ④ 会话桥接服务同端口族、可按路由前缀区分或由 bridge 统一反代；若拆分端口，须在 internal-model-api 中写明并报 captain）
   - 端点：`GET /health/ready`（未加载完成返回 503，就绪 200 带模型名/版本）、`POST /v1/verify-consent`（multipart 或 JSON base64 音频 + `challenge_text`，返回 `transcript`、`similarity`、`matched`，细节与 Muse-back 在 `contracts/internal-model-api.md` 对齐）。
   - 模型：`faster-whisper`（CPU int8，`small` 或更小；中文可加 `initial_prompt`）或等效 CPU 方案；权重放仓库外 `D:\Sentiluna\models\...`，路径读 `.env`。
   - 与 backend 的 venv 完全隔离；异步/线程池避免阻塞事件循环。
2. **内部接口契约对齐**：与 Muse-back 共同确认 `contracts/internal-model-api.md`（Muse-back 起草，你确认字段）；M2 的 `/v1/sessions`、`WS /v1/sessions/{id}/stream` 先写占位文档，本轮不实现。
3. **启动脚本与 README 更新**：一条命令启动 M1 ASR 服务（读取根 `.env`，不写死密钥）。
4. 单测/冒烟：合成或真实短音频（含/不含目标 4 位数字）测试通过；`gpu_workers/reports/M1-model.md` 交付报告（启动命令、健康检查输出、样例转写与相似度、commit）。

## 约束

- 只在 `gpu_workers/` 写文件；权重/大文件不入 git；Python 读写显式 utf-8，路径用 pathlib。
- 不实现 cascade 模式、不实现 CTEG；④ 仍不得每次请求 subprocess 重跑。
- 提交前拿 `gpu_workers/.git-lock`；只 `git add gpu_workers/`。
