# T17.3.6.5 · 跨时灯塔 L03/L05 双视角演出

基线为已合并 PR #76 的 `77371cb`。以下映射只用于《跨时灯塔》1.2.0 的个人投影。

| 章节与场景 | 角色 | 接受版本中的结构化触发 | 授权 cue | 表现 |
| --- | --- | --- | --- | --- |
| L03 calibration | A | 本人的发射器光型从已知状态变化 | `a_emitter_setting` | 守灯人静帧 |
| L03 calibration | B | 本人光束从模糊转清晰，或光束对照首次确认 | `b_receiver_setting` | 观测台静帧 |
| L03 calibration | A / B | 活跃挑战 ID 在 open、responded、verified 阶段出现 | `a_emitter_setting` / `b_receiver_setting` | 两端阶段字幕。省略具体拍序和档案 |
| L03 repair | A / B | 当版 `signal_locked:signal_locked` | `a_signal_locked` / `b_signal_locked` | 公共样片、角色字幕及授权静帧 |
| L05 repair | A | 新 `range_id` | `a_clock_repaired` | 授权时钟静帧，不显示潮汐值 |
| L05 repair | B | 有电时的新 `scan_id` 或已验证的 `verification_id` | `b_scan_ready` | 授权扫描静帧、可选扫描就绪音 |
| L05 decision | A / B | 当版 `route_confirmed:route_confirmed` | `a_decision_ambience` / `b_decision_ambience` | 公共样片和两端各自静帧 |
| L05 completed | A / B | 当版 `game_completed` 与共同结局 ID | `{a,b}_{guide_now,wait_tide}` | 各自的授权结局静帧 |

## 播放与权限

- 调度器沿用连续版本、实时或命令确认来源、存档、会话代和角色检查。内部阶段缺少公共里程碑，因此读取各自投影中已经存在的枚举、状态位与证据标识。调度基线只保存这些标识，字幕和画面不包含具体节拍、潮汐值、证据 ID 或搭档读数。
- UI 按确认版本和镜头 ID 排序。同一版本重读和恢复只更新基线。断电、重扫或挑战失效使旧证据对应的排队和正在显示的镜头失效。复电本身没有扫描证据，重新采集可为新的证据 ID 播一次。
- 在 1.2.0 中，B 的光束聚焦和共同结局交给统一播放器。旧剧本版本、设备现场反馈及原 AudioControls 操作音效继续按原策略运行。
- 灯塔样片为本轮原创的抽象夜海、塔影和扫光，320×180、24 fps、3 秒、无声 VP9，PNG 备用海报来自首帧。公共素材没有线索、文案或解题坐标。不同角色按已有媒体端点读取各自获准的静态图像。B 可主动播放已授权的扫描就绪音。未发布正式素材。

## 验证

从 `backend` 运行 `uv run --locked python -m tests.lighthouse_cutscene_browser`。流程复用既有 L03/L05 路线和两种结局，用真实 SQLite、HTTP、WebSocket 和独立 Chromium 上下文。专项验收拦住选定版本的 HTTP 补读以确保依赖真实 WS，并直接验证拒绝操作的真实 HTTP 错误码。既有路线保留原 UI 错误断言。

- Windows Chromium 158 本轮专项通过两条 v28 路线。真实媒体验证了自然结束、两段视频字幕、B 授权音效、手动跳过、拒绝视频下载后静态降级及 reduced-motion。使用浏览器网络模拟和页面生命周期事件分别验证断网、前后台恢复与旧元素释放。检查 A/B 两个方向的媒体 404，使用导航与真实认证会话验证切档和切角色。扫描、复扫队列按序，重复版本、断电、刷新和迟到回调不重放旧演出。
- 前端全量 34 个文件、577 项通过，含灯塔新增 8 项。TypeScript、生产构建、Prettier、Ruff lint、Ruff format 和差异检查通过。
- 本机 Lighthouse 领域与 SQLite API 专项 33 项通过。两项进程强制退出测试在 Windows 收到 `httpx.ReadError [WinError 10054]`，其断言期望 `RemoteProtocolError`。干净基线 `77371cb` 复现相同两项异常，位置分别为 `test_lighthouse_tide.py:194` 和 `test_lighthouse_signal.py:167`。完整 Linux 后端数据以 PR 的 CI 结果为准。

阅读顺序为 `catalog.ts`、`lighthouse.ts`、`scheduler.ts` 的 `update()`、播放器静态分支和双浏览器验收脚本。T17.3.6.5 仅覆盖灯塔 L03/L05 技术接入。正式动画与许可、移动端实测和综合验收仍需独立完成。
