# flashhead_worker (M2)

GPU 1 常驻 FlashHead Lite 引擎，计划实现：

- 启动时加载一次 `SoulX-FlashHead-1_3B/Model_Lite` + `VAE_LTX` + `wav2vec2-base-960h`，固定在 `CUDA_VISIBLE_DEVICES=1`。
- 启动 warmup：预编码一张 512x512 参考肖像并跑首块推理（触发 `torch.compile` 编译），完成后置 `ready=True`；此前 `GET /health/ready` 返回 503。
- 会话初始化：`prepare_params` 等价调用，缓存肖像的 LTX-VAE 潜变量 `ref_img_latent`（会话级复用，不重复编码）。
- 输入：16kHz 单声道 PCM（由 `resample_poly`/`torchaudio` 高质量重采样得到）；按输入音频时钟每 25fps 取 640 采样点/帧，按官方流式切块（Lite 每块 24 帧 = 15360 采样点 = 0.96s）生成 512x512 帧。
- 输出：逐帧 RGB numpy/JPEG + 与帧时间戳对齐（毫秒）的 16kHz PCM。
- 唤醒/打断：清空未消费音频与画面队列，重置运动帧状态与调度器。

实现时必须复用官方 `flash_head.inference` / `FlashHeadPipeline`，不得每轮 subprocess 调用 `generate_video.py` 或 `inference.py`。Windows 下不依赖 flash_attn（代码回退 SDPA）；torch.compile 需 triton 支持或按配置关闭。
