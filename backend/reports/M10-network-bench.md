# MUSE-M10-02 网络抖动基准报告：服务器直连 vs 公网 wss

- 任务：MUSE-M10-02（Muse-captain -> Muse-back），配合用户卡顿 benchmark
- 工具：`backend/scripts/m10_network_bench.py`（真实后端 + 真实 bridge，仅环境变量传凭据，不落库）
- 采样方法：真实中文 SAPI 长问题语音（约 9s 语音 + 900ms 静音）触发长回复；记录每个 `0x02/0x03` 的 wall-clock 到达时间（`perf_counter_ns`）与媒体 `timestamp_ms`；不中断、等待 `reply.done`；同时校验媒体时间戳连续/帧完整/仅 1 次 `reply.start`。
- 样本：
  - 服务器直连 `ws://127.0.0.1:18100`：session `f62d1601-920f-4b42-85b4-384ef44d0659`，reply `e96e0ca0324f467b`，音频 **93.12s**（4656 audio / 2328 video，6984 帧），create 0.472s、ws_connect 0.004s、start→ready 0.147s、首帧 after reply.start 1.981s、总时长 95.095s。
  - 公网 `wss://sentiluna.linkling.cn`：session `1dc80f8e-4196-4d0e-9448-a0e29c2acbff`，reply `ffb763ef48ca465d`，音频 **37.44s**（1872 audio / 936 video，2808 帧），create 1.310s、ws_connect 2.352s、start→ready 0.531s、首帧 after reply.start 1.508s、总时长 39.312s。
  - 两者均满足 ≥30s；`reply_start_count=1`；`0x02/0x03` 异常 0；媒体 tick 间隔恒 40ms、媒体音频间隔恒 20ms（见下表）。
  - **Caveat**：公网采样期间 node-3 bridge 上另有一个其他测试者的在线会话（worker `8a2f145d5db4461b`，per Muse-model 日志），单并发下我们的轮次正常完成（仅 1 次 reply.start、时间戳连续）；网络传输统计不受其影响，但生成耗时可能受 GPU 竞争影响。公网样本时长 37.4s 较短，尾部极端值受样本量限制。

## 1. 媒体时间戳 vs 到达间隔分布（单位：ms）

定义：
- **帧到达间隔**：任意相邻 `0x02/0x03` 帧到达墙钟间隔（bridge 每 40ms tick 发送 3 帧：audio ts、audio ts+20、video ts+30，因此正常帧间隔为 ~0ms（tick内 burst）+ ~40ms（tick间））。
- **tick 到达间隔**：按媒体时间戳 40ms 对齐分组，每个 tick 取首帧到达时间，相邻 tick 到达墙钟间隔（理想 40ms）。
- **簇**：相邻帧/tick 到达间隔 >60ms 记为一次分簇/停顿。
- **tick jitter** = tick 到达间隔 − 40ms。
- **media tick / audio interval**：验证媒体时间戳本身连续（均为 40ms / 20ms）。

| 指标 | 服务器直连（93.12s） | 公网 wss（37.44s） |
| --- | --- | --- |
| media tick interval p50/p95/p99/max | 40.0 / 40.0 / 40.0 / 40.0 | 40.0 / 40.0 / 40.0 / 40.0 |
| media audio interval p50/p95/p99/max | 20.0 / 20.0 / 20.0 / 20.0 | 20.0 / 20.0 / 20.0 / 20.0 |
| **帧到达间隔** p50 / p95 / p99 / max / mean | **3.59 / 40.95 / 56.01 / 426.17 / 13.33** | **0.01 / 84.93 / 274.37 / 1137.13 / 13.47** |
| 帧到达 簇数（>60ms） | 52 | **182** |
| 帧到达 >40ms / >80ms / >120ms / >200ms / >400ms 计数 | 395 / 30 / 9 / 2 / 1 | 221 / 155 / 117 / 68 / 8 |
| **tick 到达间隔** p50 / p95 / p99 / max / mean | **39.75 / 56.36 / 91.96 / 426.97 / 40.00** | **0.02 / 237.51 / 392.59 / 1137.17 / 40.43** |
| tick 到达 簇数（>60ms） | 86 | **180** |
| tick 到达 >40ms / >80ms / >120ms / >200ms / >400ms 计数 | 1097 / 33 / 12 / 2 / 1 | 218 / 153 / 117 / 68 / 8 |
| **tick jitter( vs 40ms)** p50 / p95 / p99 / max / mean | **-0.25 / 16.36 / 51.96 / 386.97 / -0.00** | **-39.98 / 197.51 / 352.59 / 1097.17 / 0.43** |

**解读**：
- 媒体时间戳本身完全连续（40/20ms），两场景均无错序/丢帧问题；差异全部在网络/传输到达墙钟。
- 服务器直连：tick 到达 p50≈39.75ms（稳定 40ms 节拍），p95 56.36ms，p99 91.96ms；偶发 1 次 >400ms 停顿（426.97ms，来自服务器→18092 SSH 反向隧道/调度偶发）。
- 公网 wss：tick 到达 **p50≈0.02ms**（约一半 tick 以多 tick 突发到达：Cloudflare/隧道/网络缓冲后一次性释放），随后出现长停顿：p95 **237.51ms**、p99 **392.59ms**、max **1137.17ms**；>400ms 停顿 8 次，>200ms 68 次；帧到达最大间隔 1137ms。

## 2. 音频帧到达相对媒体时间线的累计偏移 → 前端缓冲消耗

对每个 `0x02` 音频帧计算相对首帧的累计偏移（正值=落后于媒体时钟=消耗前端缓冲；负值=提前到达形成松弛）：
`offset = (arrival_i - arrival_0) - (ts_i - ts_0)`。
若前端以 lead 缓冲 L 启动播放（媒体帧应在 `arrival_0 + L + (ts_i-ts_0)` 前到达），则 `offset > L` 的帧会 underrun；不出现 underrun 所需最小 lead = `max(0, max(offset))`。

| 指标 | 服务器直连（4656 audio帧） | 公网 wss（1872 audio帧） |
| --- | --- | --- |
| offset p50 / p95 / p99 / max / min / mean (ms) | **-5.27 / 20.67 / 105.42 / 390.96 / -25.82 / -5.27** | **247.86 / 606.04 / 941.87 / 1301.71 / -19.96 / 292.79** |
| **零 underrun 所需最小 lead** | **390.96ms** | **1301.71ms** |
| lead=80ms（原前端）underrun 帧数 | 64 / 4656（1.37%） | **1824 / 1872（97.44%）** |
| lead=300ms underrun 帧数 | 5 / 4656（0.11%） | **747 / 1872（39.90%）** |
| lead=400ms underrun 帧数 | 0 / 4656（0%） | **360 / 1872（19.23%）** |

- 直连场景：offset 中位 -5ms（略提前到，存在松弛），p95 20.67ms、p99 105ms；80ms 缓冲仅 1.4% 帧晚到，300ms 基本消除（0.11%），400ms 无 underrun；单次 427ms 隧道停顿推高 max 到 391ms，需要 ≥400ms 或自适应缓冲才能完全零 underrun。
- 公网场景：累计偏移中位 **248ms**、p95 **606ms**、p99 **942ms**、max **1302ms**；80ms 缓冲几乎必然持续 underrun（97.4% 音频帧晚于播放时钟），300ms 仍有 39.9% 帧晚到，400ms 仍有 19.2% 帧晚到；**本样本需要约 1.3s 缓冲才能在网络抖动下零 underrun**。这直接量化了“网络 jitter 对前端缓冲的消耗”：公网路径的缓冲消耗远大于 bridge slice 生成停顿，是用户听到卡顿的主因。

## 3. 与 bridge 发送墙钟的对比

- 服务端发送节拍（bridge 侧已由 Muse-model 验证）：sender 首帧初始化后媒体时间戳严格 40ms/tick（`0x02` +20ms、`0x03`=tick+30ms），late_resync 仅计数不跳时间戳；Muse-model M9/M10 benchmark 记录本机直连 sender `tick_interval` p95≈41.6ms / max≈58.7ms、underruns=0。
- 接收侧（后端→浏览器 WS 客户端）：
  - 服务器直连接收 tick p95 **56.36ms** / max **426.97ms**，说明即使 `18100 ↔ 18092` 本机 SSH 隧道也会给发送节拍叠加 15–385ms 抖动/偶发长停顿；
  - 公网接收 tick p95 **237.51ms** / p99 **392.59ms** / max **1137.17ms**，且 p50≈0.02ms 代表网络缓冲造成“先攒后放”的突发化（mean 仍≈40ms）；即 Cloudflare + 公网 + 隧道叠加后，到达分布严重偏离 bridge 的 40ms 发送墙钟。
- 结论：bridge 发送端媒体/墙钟节拍正确，后端无额外缓冲/合批；网络路径（尤其公网 Cloudflare+SSH 反向隧道）是抖动与突发的主要来源。已向 Muse-model 请求本次两 reply（`e96e0ca0…` / `ffb763ef…`）的 `ws_turn_sender` 墙钟摘要用于进一步对照（若日志无逐 tick 时间戳，以上接收侧分簇即等价测量）。

## 4. 建议

1. **前端播放缓冲**：仅 80ms lead 在直连/公网均会 underrun；建议至少 **≥400–500ms 固定缓冲**，并实现基于到达间隔 p95/p99 的自适应 jitter buffer（公网样本需要 ~1.3s 才能零 underrun，或通过丢帧/变速追赶限制延迟上限，同时保持时间戳主时钟）。
2. **网络路径优化（最大收益）**：公网 `Cloudflare → nginx → 18100 → 18092 SSH 反向隧道 → node-3` 多跳叠加是突发/长停顿主因；可考虑国内直连入口（不经 Cloudflare）、backend 与 bridge 同机/内网直连（去掉 18092 SSH 隧道），或对 WebSocket 路径做 QoS/长连接 keepalive 优化。
3. **bridge 侧**：继续保证媒体时间戳连续（已修复 reanchor），保持 1 slice 预缓冲；若公网下仍偶发 >400ms 停顿，可评估加大预缓冲/降低 JPEG 质量减瞬时带宽。
4. **监控**：生产可在后端/前端埋点记录 tick 到达 p95/p99 与播放缓冲水位，超过阈值提示切换 turn-mp4 或降级。

## 5. 复现

```
# 服务器直连（服务器上执行）
M10_SPEECH_WAV=/tmp/m8_long_speech.wav M10_RAW_OUT=/tmp/m10_raw_direct.json \
M10_API_BASE=http://127.0.0.1:18100/api/v1 M10_WS_BASE=ws://127.0.0.1:18100 \
M10_USER_EMAIL=... M10_USER_PASSWORD=... M10_PERSONA_ID=... \
/opt/muse/venv/bin/python /tmp/m10_network_bench.py

# 公网 wss（本地执行）
M10_SPEECH_WAV=... M10_RAW_OUT=... \
M10_API_BASE=https://sentiluna.linkling.cn/api/v1 M10_WS_BASE=wss://sentiluna.linkling.cn \
backend/.venv/Scripts/python.exe backend/scripts/m10_network_bench.py
```
原始到达数据保存在本地 `D:\Sentiluna\data\tmp\m10_raw_direct.json`、`m10_raw_public.json`（不入库）；脚本输出 JSON 含上述全部分析字段。

## 3.1 补充：bridge 实际 `ws_turn_sender` 墙钟日志对照（Muse-model 提供）

两条 reply 的 node-3 `bridge.log` 摘要（PID 80446，无逐 tick 原始序列，p99 未单独记录）：

| sender 指标 | 直连 `e96e0ca0324f467b`（93.12s，2328 tick） | 公网 `ffb763ef48ca465d`（37.44s，936 tick） |
| --- | --- | --- |
| frames / slices | 2328 / 97 | 936 / 39 |
| tick_interval min/p50/p95/max/mean | 2.2 / **40.2** / **41.5** / **96.7** / 40.0ms | 25.7 / **40.2** / **41.5** / **52.7** / 40.0ms |
| tick_jitter(vs 40ms) p50/p95/max | 0.5 / 3.6 / 56.7ms | 0.5 / 3.6 / 14.3ms |
| tick fast<30 / normal 30–50 / late >50 | 11 / 2304 / 12 | 1 / 933 / 1 |
| underruns / late_resyncs / underrun_waits | 2 / 2 / 0 | **0 / 0 / 0** |
| prebuffer_wait_ms | 760.5ms | 772.3ms |
| send_ms p50/p95/max | 2.0 / 18.2 / 57.1ms | 2.0 / 16.7 / 52.7ms |
| producer slice p50/p95/max | 764.3 / 781.5 / 811.0ms | 760.9 / 771.9 / 774.2ms |

**发送墙钟 vs 接收到达对照**：

| 阶段 | 直连 sender → 直连 receiver | 公网 sender → 公网 receiver |
| --- | --- | --- |
| tick p50 | 40.2 → 39.75ms（-0.45ms） | 40.2 → **0.02ms（突发化）** |
| tick p95 | 41.5 → **56.36ms（+14.9ms）** | 41.5 → **237.51ms（+196ms）** |
| tick max | 96.7 → **426.97ms（+330ms）** | 52.7 → **1137.17ms（+1084ms）** |
| 结论 | 服务器本机 SSH 隧道（18100↔18092）偶发引入最高 ~330ms 附加停顿（sender 仅 2 次 late ≤96.7ms） | sender **0 late / 0 underrun / 0 underrun_wait**，但接收 p50≈0ms 突发化、p95 237ms、p99 393ms、max 1137ms，**抖动几乎全部由公网/Cloudflare/隧道传输侧引入** |

该对照进一步证实：bridge 发送墙钟与媒体时间戳节拍正常（p50/p95≈40.2/41.5ms，不丢帧、不跳 ts），后端转发无缓冲；公网路径把均匀 40ms tick 攒成突发再集中释放，是前端缓冲消耗（中位 248ms、p95 606ms、p99 942ms、max 1302ms）与用户卡顿/断续的主因。直连侧剩余的 427ms 最大停顿来自服务器↔node-3 的 18092 SSH 反向隧道，去隧道/内网直连可同时消除。

## 6. 服务器→node-3 隧道抖动评估（M10-06）

### 6.1 当前拓扑（三跳 SSH + 本地 Windows 单点）

由 `.local/keep_tunnels.ps1` 与服务器 `ss` 核对：

```
浏览器 → Cloudflare → nginx → Aliyun 18100 (backend)
  → Aliyun sshd 127.0.0.1:18092
  → 反向 SSH（公网，ServerAliveInterval=15/Count=3）→ 本地 Windows 笔记本
  → 本地 ssh -L 127.0.0.1:18092:127.0.0.1:18091 -J yy@172.25.8.151 lsc@192.168.2.93（ServerAliveInterval=20）
  → 跳板机 172.25.8.151 → node-3 (192.168.2.93) bridge 127.0.0.1:18091
```

- 路径包含 **Aliyun→家庭宽带→本地笔记本→跳板机→node-3** 多次 SSH/TCP 转发；18091(ASR)/18092(bridge) 共用一条反向 SSH 连接（SSH channel 多路复用，存在队头阻塞可能）；本地 Windows 笔记本是单点（休眠/网络波动/进程调度都会注入抖动）。
- `keep_tunnels.ps1` 每 8s 探测 18092 health，失败才重启隧道；`ServerAliveInterval=15` 仅用于保活，不降低转发路径抖动。

### 6.2 分层实测（60 次 `GET /health/ready` 或本地 HTTP，ms）

| 测量路径 | p50 | p95 | p99 | max | mean |
| --- | --- | --- | --- | --- | --- |
| 本地直连临时 HTTP 服务 `127.0.0.1:18999`（基准） | 6.9 | 23.5 | 25.7 | 25.7 | 9.1 |
| 本地→node-3 现有 `-L` 前向隧道 `127.0.0.1:18092` | **62.0** | 72.7 | 74.5 | 74.5 | 62.6 |
| 服务器→本地 反向 SSH 隧道（临时 `-R 18999`，`Compression=no`、`aes128-gcm`、`ServerAliveInterval=5`、`TCPKeepAlive=yes`） | **87.2** | 93.3 | **151.4** | 151.4 | 87.7 |
| 服务器→node-3 端到端 `127.0.0.1:18092`（反向+前向两段叠加） | **93.5** | **120.1** | **156.2** | 156.2 | 95.6 |

- 反向 SSH 隧道单独就引入约 **80ms 基础 RTT** 与最高 **151ms** 尾部（`Compression=no/aes128-gcm` 下仍如此，说明主要成本是公网 RTT/拓扑而非压缩或加密算法）；本地→node-3 前向隧道约 62ms。
- 长回复 WS（§3.1）：bridge sender tick p50/p95/max = 40.2/41.5/**96.7ms**（2 次 late）→ 服务器直连接收 39.75/56.36/**426.97ms**；隧道使 p95 +14.9ms、max +330ms；叠加公网 Cloudflare 后达 p95 237ms / max 1137ms。
- 结论：**SSH 隧道偶发 +330ms 主要由“反向 SSH 经家庭宽带+本地 Windows 笔记本+前向跳板 SSH”的多跳拓扑与 TCP 重传/调度造成**，不是压缩/加密开销；单纯改 SSH 参数（关压缩、换 cipher、autossh/ServerAlive 调小）只能改善断线自愈，**无法消除公网 RTT/多跳抖动**。

### 6.3 更稳方案评估（按收益排序，需 infra/captain 授权实施）

| 方案 | 做法 | 预期收益 | 代价/风险 |
| --- | --- | --- | --- |
| **A. 去掉本地笔记本中转（首选）** | 在 node-3（或跳板机侧）直接起反向隧道到 Aliyun：`ssh -R 127.0.0.1:18092:127.0.0.1:18091 -N -o Compression=no -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o TCPKeepAlive=yes <user>@<Aliyun>`；若 node-3 不能直连 Aliyun，则在 node-3 上用 `ProxyJump JumpHost` 建立到 Aliyun 的反向隧道（比“本地反向+本地前向”少一次公网家庭宽带与本地隧道进程） | 去掉 ~80ms 家庭宽带 RTT 跳与本地 Windows 单点；接收侧 tick p95 有望从 56ms 接近 sender 41.5ms，消除 +330ms 尾部中的本地跳 | 需 node-3→Aliyun 网络可达（直连或 ProxyJump）；ASR 18091 若仍在本地需保留独立隧道/迁移；需在 node-3 上配自启保活（NSSM/systemd/WinSW/autossh） |
| **B. 专用单端口反向隧道/独立连接** | 反向隧道按 18091/18092 分两条独立 SSH 连接（避免共享 channel 队头阻塞）；托管在 node-3/Linux 稳定主机而非笔记本；用 autossh/systemd 或 WinSW 守护 `ExitOnForwardFailure=yes` | 降低通道复用队头阻塞与笔记本休眠/网络切换影响；保活更可靠 | 运维复杂度略增；仍不消除公网 RTT |
| **C. WireGuard / Tailscale / frp（推荐中长期）** | Aliyun 与 node-3 建 WireGuard（UDP，内核态）或 Tailscale；backend 直连 node-3 内网 IP:18092；或 frp QUIC/yamux 反向代理 | 去掉 SSH 多路复用/转发开销与本地跳；UDP/低开销 VPN 抖动通常优于 SSH 隧道；内网直连后 tick 应接近 bridge sender | 需在 Aliyun 开 UDP 端口/装 WireGuard、配置密钥与安全组；需 infra 维护；frp 需额外进程 |
| **D. 压缩/加密参数调整** | `Compression=no`、`aes128-gcm@openssh.com`、`ServerAliveInterval=5/Count=3`、`TCPKeepAlive=yes` | 几乎无收益（实测 `Compression=no+aes128-gcm` 仍 p50 87ms/p99 151ms）；仅建议作为基线配置，勿期望消除抖动 | 无风险，可作为 A/B 的配套 |
| **E. 后端/桥接同机部署** | 将 backend 与 bridge 部署在同一 GPU 主机或同云 VPC（无 SSH 隧道） | 彻底消除 18092 隧道；直连 RTT <1ms | 需迁移后端/数据库访问与部署；当前架构改动大 |

### 6.4 建议

1. 先在 infra 层验证 node-3 能否直连 Aliyun（或经 ProxyJump）：可行则采用 **方案 A**（node-3 直接反向隧道到 Aliyun 18092，不经本地 Windows 笔记本）；保活改由 node-3 侧 autossh/systemd/WinSW 负责，并保留 18091 ASR 独立隧道。
2. 中期采用 **方案 C (WireGuard/Tailscale)** 或同云部署；同时给 18092 单独连接避免与 ASR 共用 channel。
3. 前端侧仍需保留 ≥550ms（现 0.55s 自适应至 0.8s）缓冲并观察 p95/p99；网络路径改善后可将 buffer 下调。

### 6.5 说明

- 临时隧道/端口已清理；未修改任何 infra 配置或 keep_tunnels 脚本（仅评估）。
- 公网长回复两轮/cooldown 最终 e2e 待 front/model 本轮修复部署后执行，届时在 §7 补记接收端 p95/max、音频 offset max、打断与 usage。
