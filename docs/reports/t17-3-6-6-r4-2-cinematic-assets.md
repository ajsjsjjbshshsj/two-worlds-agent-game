# T17.3.6.6-R4.2 · 剧情镜头候选

基线 `codex/bootstrap@88afb0ed` 已包含 PR #83、#84 和 #85。开发分支为 `codex/t17-3-6-6-r4-2-cinematic-assets`。四段成片、静态海报和字幕均处于 `production_candidate`。台账保留原有 73 行并新增 20 行，`approved` 仍为 0。

## 成片与触发

| 镜头 | 分镜与语气 | 确认事件与 A/B cue | 时长 | MP4 / WebM / PNG（字节） |
| --- | --- | --- | ---: | --- |
| 导轨接通 | 雨夜沿断轨推进，机械支架合拢，指示灯亮起后拉远 | `boarding` 的 `rail_installed`，A `boarding_a_rail_connection`，B `boarding_b_station_ambience` | 7 秒 | 2,213,760 / 1,775,141 / 1,077,536 |
| 直接归站 | 雾中出现车灯，列车驶入站台，暖光映在湿润地面，最后停稳 | `completed` 的 `game_completed:return_station`，A `completed_a_return_station_a`，B `completed_b_return_station_b` | 9 秒 | 1,923,832 / 1,325,226 / 1,041,341 |
| 信号锁定 | 从近处观测设备看向远处灯塔，暖光穿过海雾并稳定，结尾保留海面反光 | `repair` 的 `signal_locked`，A `a_signal_locked`，B `b_signal_locked` | 7 秒 | 494,723 / 118,944 / 658,651 |
| 立即引航 | 船从暗海驶入灯塔暖光，尾浪展开，船体逐渐显露 | `completed` 的 `game_completed:guide_now`，A `a_guide_now`，B `b_guide_now` | 9 秒 | 839,583 / 289,640 / 708,828 |

[导轨接通 MP4](../../frontend/src/3d/assets/cinematics/rail_join.mp4) · [直接归站 MP4](../../frontend/src/3d/assets/cinematics/homecoming.mp4) · [信号锁定 MP4](../../frontend/src/3d/assets/cinematics/signal_lock.mp4) · [立即引航 MP4](../../frontend/src/3d/assets/cinematics/guide_ship.mp4) · [海报、WebM 与字幕目录](../../frontend/src/3d/assets/cinematics/) · [Blender 工程](../../art-src/cinematics/)

四段使用同一套冷环境、暖叙事光的构图原则。星轨以湿轨、雨和暖车厢建立近远层次，灯塔以海雾、波面和稳定光束建立空间联系。几何、程序材质、光、雾和相机关键帧在 Blender 内原创制作，未采用第三方模型、素材、配乐或字体。归站初版的立柱遮挡了车头，调整机位拍摄后选取第 206 帧为海报。其余海报对应成片第 119、137、158 帧。

| 镜头 | 简体中文字幕时间轴 |
| --- | --- |
| 导轨接通 | 0.7–2.9 秒「雨声盖住了最后一声机械回响。」、3.7–6.7 秒「导轨接上了。前方的路恢复了连接。」 |
| 直接归站 | 1.0–3.8 秒「雾里，一束车灯慢慢靠近。」、5.0–8.7 秒「列车已经归站。站台上的灯还亮着。」 |
| 信号锁定 | 0.7–3.2 秒「海雾深处，光束一点点清晰起来。」、3.9–6.8 秒「信号已锁定。两端重新取得联络。」 |
| 立即引航 | 1.0–3.9 秒「船开始前进，灯塔的光掠过海面。」、5.2–8.7 秒「灯光仍在。两端的等待有了回应。」 |

## 制作与本地复现

Windows 便携 Blender 4.3.2、Eevee Next、RTX 4060 Laptop GPU（驱动 581.80）、FFmpeg/FFprobe 8.1.1。每帧 8 个 Eevee 样本。中间图像序列保留在本地 `work/`。实际成片为 1280×720、24 FPS、16:9、SDR BT.709、yuv420p，各含一条无音轨视频流。MP4 为 H.264 High 3.1 faststart，兼容版为 VP9。8 个视频均低于 4 MiB。各 PNG 为 1280×720，JSON 保存中文替代文字、镜头时长和字幕时间段。通用 `encode.py` 使用 BT.709 矩阵转换并显式写入原色和传输信息。

在仓库根目录运行以下命令。`$blender` 指向本机 Blender 4.3.2，FFmpeg 和 FFprobe 在 PATH 中。复渲染后先人工回看片段，再按台账审查流程更新产物哈希。

```powershell
foreach ($shot in @('rail_join','homecoming','signal_lock','guide_ship')) {
  & $blender -b -t 8 --python-exit-code 2 --python art-src/cinematics/render.py -- $shot work/r42-render
}
backend/.venv/Scripts/python.exe art-src/cinematics/encode.py work/r42-render rail_join homecoming signal_lock guide_ship
```

## 接入与访问边界

1. `cinematic-events.ts` 绑定 1.2.0 的既有里程碑及每个角色自己的 cue。`scheduler.ts` 继续按存档、剧本版本、角色、会话代次和连续确认版本入队。绕行救援和等潮结局继续使用各自既有表现。
2. `catalog.ts` 从正在播放的个人快照读取授权 cue。候选共享画面只含共同叙事。R4.2-R1 的候选视频不携带声轨，播放器也不请求 cue 中声明的附加声音。非候选演出仍从本人 cue 申请受保护声音，沿用授权和重复播放保护。字幕没有轨道编号、功率、拍序、角度、坐标或操作答案。[R1 复验](t17-3-6-6-r4-2-acceptance-closeout.md#6-r42-r1--候选视频保持无声)
3. `CutscenePlayer.vue` 一次只挂载一段视频，检测 H.264，再选择兼容 WebM。原有 `currentTime` 更新字幕。减少动态效果、节流量、低内存或视频异常时可看海报和文字。后台、断网、离页、跳过和自然结束走已有取消与释放逻辑。视频回调只影响当前演出队列。
4. 运行 `VITE_CINEMATIC_CANDIDATES=1 npm run build` 可启用独立候选模式。默认构建在模块解析时移除候选文件及字幕，查询参数无开启入口。候选模式的媒体与字幕代码也排除在 Service Worker 预缓存之外。内部包中的共同画面可被取得该包的人读取。正式私有视频需要独立授权接口。

## Chromium 播放、截图和短窗口采样

Windows Chromium 151.0.7922.34。下表截图来自真实游戏路由和原生视频解码，触发数据来自 HTTP/WS 夹具。真实双人轨迹另行执行并验证后端版本、角色授权及结局。

| 镜头 | 横屏截图 | 竖屏截图 |
| --- | --- | --- |
| 导轨接通 | [A · 1440×900](t17-3-6-6-r4-2/screenshots/rail_join-a.jpg) | [B · 430×932](t17-3-6-6-r4-2/screenshots/rail_join-b.jpg) |
| 直接归站 | [A · 1280×800](t17-3-6-6-r4-2/screenshots/homecoming-a.jpg) | [B · 390×844](t17-3-6-6-r4-2/screenshots/homecoming-b.jpg) |
| 信号锁定 | [B · 1440×900](t17-3-6-6-r4-2/screenshots/signal_lock-b.jpg) | [A · 430×932](t17-3-6-6-r4-2/screenshots/signal_lock-a.jpg) |
| 立即引航 | [B · 1280×800](t17-3-6-6-r4-2/screenshots/guide_ship-b.jpg) | [A · 390×844](t17-3-6-6-r4-2/screenshots/guide_ship-a.jpg) |

### 采样口径

- 首次可操作指标从打开存档计至页面挂载和本次权威基线就绪。首帧从注入连续确认快照计至原生 `requestVideoFrameCallback`。Chrome DevTools Protocol 记录媒体载荷和 JS 堆。每段播放前、播放中、播放后各采集 24 个页面 RAF 间隔。
- 默认画面八个 A/B 样本的页面就绪为 267.7–406.1 ms，首帧 29.6–64.3 ms，p95 约 16.7–16.8 ms。另验证一次 H.264 能力不可用时的原生 VP9 解码，首帧 65.7 ms，传输 1,775,141 字节。播放样本的传输载荷与对应文件一致，结束或跳过后 `src` 移除，播放停止。截图等待寻址后实际呈现的帧，再保存同一时刻的字幕。短样本保留三阶段 JS 堆测量，长期内存表现仍待验证。
- 星轨同时打开 3D 的短采样使用四个实际画质选项。PC 高 A/B 首帧 512.0/654.2 ms，播放中 p95 约 50.1/66.7 ms，播放前已相近。PC 标准 310.3/381.6 ms，约 33.4/50.0 ms。手机标准选项 147.0/145.9 ms，约 16.7/16.8 ms。手机低功耗选项 80.7/99.2 ms，约 16.7/16.7 ms。两档桌面短样本均高于严格帧时目标。该组 Chromium 运行未核实浏览器 WebGL 驱动归属，离线 Blender 的独显环境单独记录。RAF 衡量页面帧间隔，GPU 计时和 3D 档位 FPS 有待独立采集。

[原始 Chromium 样本](t17-3-6-6-r4-2/chromium-samples.json)

## 验证与学习顺序

- `npm run typecheck`、`npm run test:unit`（625 项）和 `npm run format:check` 通过。默认及独立候选 `npm run build` 通过。`tests.performance_asset_audit` 重算 93 项资产摘要，验证 JPEG 证据不进入发布包，默认产物排除候选内容，候选 Worker 排除新视频、海报及字幕。
- `tests.starline_endings_browser` 与 `tests.lighthouse_cutscene_browser` 在 SQLite 和真实 MongoDB 均验证通过，使用双 Chromium 登录上下文、FastAPI 和真实 WebSocket。星轨验证接轨、直接归站和绕行救援负例，灯塔验证信号锁定、立即引航、等待潮汐负例及私有媒体交叉访问返回 404。
- 浏览器夹具 17 次原生解码和 6 种生命周期检查通过，覆盖字幕拖动、自然结束、手动跳过、资源释放、减少动态、取流和解码失败、断网、切档切角色与离页。`tests.websocket_handshake_browser` 核对了三次连续恢复及四类无权握手拒绝。默认星轨播放器正常播放和中断恢复、星轨 3D 三次断网重连、Windows 原生 Demo 及真实 Chromium Cache Storage 均完成本机验证。
- Ruff 的源码与测试范围检查、格式、`uv lock --check --offline` 和 `git diff --check` 通过。Windows 全量 pytest 首轮遇到 Docker 引擎退出和 MongoDB 连接拒绝，Docker 恢复后使用真实 MongoDB 8.0.34 重跑。完整远端回归和隔离 HTTPS/WSS 的结论以 [PR #86 Checks](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/86/checks) 和 PR 验收摘要为准。
- 阅读顺序建议从 `cinematic-events.ts` 看同一事件如何区分 A/B；随后读 `catalog.ts` 的媒体验证、`CutscenePlayer.vue` 的视频和海报分支，以及 `performance_asset_audit.py` 如何实际检验字节及缓存边界。

本轮等待 PR 审查。Safari、iPhone/Android 真机、可确认 GPU 帧耗时、四档持续性能、人工美术与权利签核继续开放。PR #85 首次 CI 的 WebGL 上下文释放偶发超时继续保留。尚待制作的镜头包括绕行救援、等待潮汐、挑战回信、潮汐复扫及其余章节转场。下一学习环节为 R4.3 的声音候选制作，整体 T17.3.6.6 保持开放。
