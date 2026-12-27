# gpu_workers tests

- M0：`scripts/download_models.py` 的 `--dry-run`、`--check-urls`（ModelScope 与 hf-mirror 各 17 个文件全部通过）与 `py_compile` 已执行，结果记录在 `reports/M0-model.md`。
- M1+：将在此目录加入单元/冒烟测试：
  - 下载脚本 manifest 校验与断点续传测试
  - 12 字节大端帧头 `>B3xQ` 编解码测试
  - 16kHz 重采样与 640 采样点/帧对齐测试
  - 肖像 LTX-VAE 潜变量会话级缓存复用测试
  - `/health/ready` 预热 503 -> 200 状态机测试
  - WS 打断后队列清空测试
