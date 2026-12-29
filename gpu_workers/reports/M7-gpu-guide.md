# MUSE-M7-02 交付报告：云 GPU 使用全过程详解（LaTeX -> PDF）

- 任务：`MUSE-M7-02`（Muse-captain -> Muse-model；授权写 `docs/guides/`）
- 交付物：
  - `docs/guides/cloud-gpu-guide.tex`
  - `docs/guides/cloud-gpu-guide.pdf`
- 规格：A4，`ctexart` 11pt，`fontset=windows`（中文 SimSun/黑体，拉丁 Times New Roman / Arial / Consolas），页眉（文档名 + 当前章）与页脚页码，封面、摘要、目录、9 章正文、TikZ 示意图 2 幅、booktabs/tabularx 表格与 longtable 速查表、listings 代码块、tcolorbox 提示/警告框。
- 页数：**30 页**；PDF 大小约 513KB。

## 内容覆盖

1. 导论与全景：任务七阶段、网络拓扑（TikZ）、共享节点角色/权限约定、检查点思维。
2. SSH 与网络：公钥认证/主机指纹原理、ssh config/ProxyJump/免密/ssh-agent、本地/反向/动态端口转发、无外网节点借用本地代理、网络抖动排错与安全红线。
3. GPU 底层架构：SM/warp/分支发散、寄存器/共享内存/L2/HBM、带宽、PCIe/NVLink/MIG、Tensor Core 与精度、显存/算力估算、驱动/CUDA/cuDNN/PyTorch/glibc 兼容链及项目脱敏经验（CentOS 7/glibc 2.17/驱动 535 → torch 2.6.0+cu118、xfuser 0.4.3、triton stub 等）。
4. GPU 使用与环境：nvidia-smi/nvtop/nvidia-smi dmon、`CUDA_VISIBLE_DEVICES` 语义、/home 环境与 /data 数据规划、micromamba 用户态 gcc/cmake/ninja/nvcc 搭建、CMake/CUDA 编译参数与验证脚本、离线/受限网络依赖安装。
5. 下载与传输：ModelScope/HF 镜像与固定 revision、Hugging Face CLI 用法、大文件续传与分片、无外网两条通路（本地下载+分片 scp、SSH 反向代理）、SHA-256 强制校验（引用 Q4_K_M 下载损坏案例）、目录规划。
6. 训练/推理架构：显存预算公式、混合精度/梯度累积/激活检查点、batch/DataLoader、DDP/FSDP/DeepSpeed ZeRO/TP/PP 对比、xfuser/compile、checkpoint 与断点续训、推理常驻/warmup/显存隔离/并发/帧流式与抖动、OOM 与异常清单。
7. 时间估算：6ND/2ND 公式、MFU、7B 全量微调算例、LoRA/推理带宽估算、扩散/语音/视频分阶段实测方法、实测校准与记录模板。
8. 后台运行与运维：tmux/screen/setsid+nohup/服务对比、PID/日志模板、日志轮转、监控命令、共享机器礼貌与红线、常见错误 longtable 速查表。
9. 交付前检查清单、术语表、延伸阅读。

所有服务器地址/账号/密钥/密码/授权码均用 `<JUMP_HOST>`、`<USER>`、`<NODE_IP>`、`<SSH_PORT>` 等占位符，无真实连接信息；项目经验仅保留技术参数并脱敏。

## 编译验证

- 环境：MiKTeX 25.12 XeLaTeX 4.16（`C:/Users/lings/AppData/Local/Programs/MiKTeX/miktex/bin/x64/xelatex`）。
- 命令：在 `docs/guides/` 下连续执行 3 次 `xelatex -interaction=nonstopmode -halt-on-error cloud-gpu-guide.tex` 以解析目录/交叉引用；三次返回码均为 0。
- 日志检查：`cloud-gpu-guide.log` 无 `!` 错误、无未定义引用、无缺失字符（拉丁字体已设为 Times New Roman / Arial / Consolas，支持 IPA 字符）；仅剩无害的 CJK 字体形状提示与 1 处 12pt 可忽略 overfull hbox。
- PDF 校验：PyMuPDF 读取 30 页；已生成 PNG 预览检查封面、目录、TikZ 图、表格与代码块排版（预览位于临时目录，不纳入仓库）。
- 仓库仅保留 `.tex` 与 `.pdf`，辅助文件（`.aux/.log/.out/.toc`）未提交。

## 备注

- 文中引用的项目经验均脱敏，未包含真实 IP、账号、私钥、密码、授权码；已做敏感字符串扫描。
- 如果后续希望改为学校/公司模板或增加英文版，可在此 `.tex` 基础上调整 `ctexart` 选项与字体配置。
