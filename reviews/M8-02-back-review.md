# REVIEW — MUSE-M8-02（Muse-back：WS 非阻塞清理 + 延迟报告 + 真实 e2e 脚本）

- 结论：**APPROVE（后端 M8-02 通过；附 4 条 P2 建议）**；但 **M8 最终总结论仍阻塞于 M8-01 的 2 项 P1（见 `reviews/M8-01-model-review.md`）** 及 front M8-03/e2e 证据。
- 审查范围：commit `65f651e`（`backend/app/api/v1/realtime_ws.py`、`backend/reports/M8-realtime-latency.md`、`backend/scripts/m8_realtime_e2e.py`、`backend/tests/test_realtime_ws.py`、`backend/tests/conftest.py`）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`backend/.venv/Scripts/python.exe -m pytest tests/test_realtime_ws.py -q -o addopts=""` → **7 passed**；全量 154 passed 为报告数据；本机未重跑真实公网 WS e2e（复测数据来自 `M8-realtime-latency.md` §5，环境凭据仅 env；当前工作区 `backend/scripts/m8_realtime_e2e.py` 有未提交后续改动，不在本 commit 审查范围内）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 非阻塞清理设计 | PASS | `realtime_ws.py:168-224,680-700`：WS handler `finally` 同步解除 `active_realtime_sessions`、写入 `closed_realtime_sessions` tombstone、`_schedule_session_cleanup` 后台任务（`stream.close≤2s` + `bridge.delete≤2s` + `_mark_session_closed≤3s`），随后 `_safe_close` 立即返回；任务登记集合并带 done 回调日志/自清理 |
| 关闭后重连保护 | PASS | 连接校验同时判断 DB `session_row.status == "closed"` 与 tombstone（`realtime_ws.py:272-282`），清理未落库期间重连也会 `VALIDATION_ERROR: session is closed` + close 4400；active 并发连接仍拒绝 4400 |
| 转发路径无新增等待 | PASS | 握手直接转发 bridge `session.ready`；`bridge_loop` 二进制收到即 `send_bytes`（原样保留 12B 头/时间戳）；本地 `session.ping` pong 不经 bridge；报告延迟拆解与代码一致 |
| 契约/字段不变 | PASS | 未改 `contracts/`、未改公开 WS 字段/close 码；`_cleanup_session` 的 close/DELETE/DB 标记行为与原同步清理等价，仅移到后台；交接给 M8-01 的 `op_lock`/wav 排序问题不在本 commit 范围 |
| e2e 脚本 | PASS | `backend/scripts/m8_realtime_e2e.py` 仅从环境变量读取 `M8_USER_EMAIL/PASSWORD/PERSONA_ID`，默认模型 UUID 非密钥；流程含 login/create/WS/ping/Turn1 帧校验/文本/usage/Turn2 interrupt+0 帧+usage 不变/close；`py_compile` 可导入；报告 §5 服务器直连 2 次 + 公网 1 次 PASS（audio 640B 异常 0、JPEG/512 异常 0、打断 55.7–93ms/公网 617ms、打断后 0 帧、usage 正确） |
| 报告与范围 | PASS（P2 脱敏） | `M8-realtime-latency.md` 含延迟拆解（Cloudflare/隧道/模型三因）、create 5.9s→0.31–0.74s、首帧/节拍/打断数据、遗留隧道风险与 warm session 契约约束；仅 `backend/` 5 文件；无密钥/凭据入库；报告含真实 persona ID `4584df7d` 需脱敏（P2） |
| 测试 | PASS | 独立 `tests/test_realtime_ws.py` 7 passed（含新增 `_drain_cleanup` 等待后台清理）；报告全量 154 passed；`conftest.py` 收尾 drain 避免 DB 提前关闭告警 |

## 2. P2 建议（不阻塞 M8-02 APPROVE）

1. **Tombstone 判定成功条件（`realtime_ws.py:154-224`）**：`_mark_session_closed` 内部捕获异常只记 warning，`_cleanup_session` 随后正常完成，`_done` 会无条件 `closed.discard(session_id)`；若 DB 更新失败，tombstone 被移除且 DB 仍非 closed，重连将绕过 tombstone（随后 bridge 已 DELETE/worker 会话未知，可能返回 4404/MODEL_UNAVAILABLE 而非严格 4400）。建议 `_mark_session_closed` 返回 bool 或在 DB 确认 closed 前保留 tombstone（或保留短 TTL），避免清理失败时出现重连窗口。
2. **报告隐私卫生**：`backend/reports/M8-realtime-latency.md` §5 出现真实演示底档 ID `4584df7d`，建议按 M7 标准脱敏为 `<DEMO_PERSONA>`；e2e 脚本/env 凭据不落盘已符合要求。
3. **e2e/bench 证据对 M8-01 P1 的覆盖**：`m8_realtime_e2e.py` 与 `m8_stream_bench.py` 目前校验帧数、640B/JPEG 尺寸、时间戳、usage、打断，但**不校验音频内容/顺序**；因此 M8-01 P1-1（`fresh_wavs` 字典序导致 ≥10 个 TTS wav 顺序错乱）即使存在也不会让 e2e 失败。请在 M8-01 修复后让 bench/e2e 至少校验音频非全零/分片顺序或输出文本内容，形成对 P1 的真正回归保护。
4. **报告/清理细节**：`M8-realtime-latency.md` 的“后端侧未发现需修复的问题”应在 M8-01 P1 修复后统一更新为最终 M8 状态；后台清理任务在应用 shutdown 时未显式等待/取消（测试 drain 已覆盖，生产优雅停机可考虑 cancel/gather）；`_cleanup_session` 的 `stream.close()` 与 bridge DELETE 顺序合理，但 DELETE 失败仅静默吞掉，建议 warning 日志（不含内部地址/凭据）。

## 3. 结论与 M8 状态

- **M8-02 APPROVE**：后端 WS 非阻塞清理实现安全，tombstone + active 集合避免关闭/并发重连，转发无额外等待，e2e 实测证据与报告一致；P2 建议可随 M8 收尾处理。
- **M8 最终结论仍为 REQUEST_CHANGES（阻塞在 M8-01）**：
  1. M8-01 P1-1 `fresh_wavs` 字典序排序导致 ≥10 个 TTS wav 音频顺序错乱（`app.py:707-711`），必须改数字序/限当前 round 并补测试；
  2. M8-01 P1-2 WS 断线清理与 §5 契约（`op_lock`/生成锁/临时文件释放）及 rmtree 竞态，需修复或经 captain 批准契约更新；
  3. 等 Muse-front M8-03（jitter buffer/前端修复）与 back/front 真实 e2e 补证据后，出最终 `reviews/M8-review.md`。

## 4. rev.2 复审（commit `65b13a0`，2026-12-31）

- 结论：**APPROVE 维持（P2 建议已处理；M8-02 通过）**
- 核对：`_mark_session_closed` 改为返回 `bool`；`_cleanup_session` 返回是否持久化 closed；`_done` 仅在 `persisted=True` 时移除 tombstone，DB 更新失败时保留 tombstone 并 warning，关闭重连窗口已封堵；清理各步骤失败增加 warning 日志（不打印内部地址/凭据）；`backend/app/main.py` lifespan 结束时 drain `realtime_cleanup_tasks`（3s 超时 cancel/gather）；`backend/scripts/m8_realtime_e2e.py` 增加 `text_final` 等校验；`backend/reports/M8-realtime-latency.md` 已移除真实演示底档 ID `4584df7d`（扫描无命中）并同步说明。
- 独立复跑：`backend/.venv/Scripts/python.exe -m pytest tests/test_realtime_ws.py -q -o addopts=""` → **7 passed**；全量 154 passed 为报告数据。
- 残留 P2（不阻塞）：e2e 脚本新增 `text_final`/时序检查，但尚未对公网真实 WS 下行音频做逐字节 WAV 顺序校验（M8-01 bench 已做）；建议后续 e2e 增加音频内容/顺序断言以防回归。
