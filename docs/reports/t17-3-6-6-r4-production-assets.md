# T17.3.6.6-R4.1 · 场景候选底图

写第 1 节时，基线是已合并的 `codex/bootstrap@70eaa6d`（PR #82）。当时 [PR #83](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/83) 仍是打开状态，所以那一轮分支没有 R3 的帧时调度。那一轮只做 R4.1：资产缺口、可复现的绘图脚本，以及四张接到现有游戏画面上的候选底图。没有新剧本，没有改双人规则、接口或剧本版本。PR #83 后来已合并，当前状态见 [第 17 节](#17-当前验收)。

## 1. 实际完成的资产

四张 1280×720 PNG。来源是 `art-src/tools/generate_scene_plates.py` 和 Pillow 12.3.0，种子写在 [清单](../../art-src/candidates/r4.1-manifest.json)。没有导入图片、字体或音源，PNG 不含 `tEXt` / `iTXt` / `zTXt`。审查状态是 `production_candidate`，不是 `approved`。

| asset_id | 角色 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `starline.scene.a.platform_plate` | 星轨 A | 533220 | `3566da4cfc817e8c4050066a47dbba2fab481606a9646ea4ab0de027b2b1b463` |
| `starline.scene.b.cab_plate` | 星轨 B | 282317 | `3df8a99f5a91dd991b8930a917863999cac8271cd6801c91b84f484a1346545e` |
| `lighthouse.scene.a.tower_plate` | 灯塔 A | 535132 | `c0d8f8a9ceb60258b8b7ae40091cad2f336918656efc7a132626ed86be2e3ea1` |
| `lighthouse.scene.b.observatory_plate` | 灯塔 B | 252114 | `883499843b3f6383d7f7232fd8476feaeced43b3d44cead9637b0d1e9fdc126b` |

有会话、且受保护背景图还没出现时，`SceneRenderer` 把当前角色这一张放在原 SVG 后面。对方的底图不加载。会话标记清空后，这张图也从页面移除。已授权的受保护背景仍然优先，候选图让位。

## 2. 尚未制作的资产

本机没有 Blender，`ffmpeg` 8.1.1 和 `ffprobe` 可用，ImageMagick 不在。因此没有 v003 `.blend`，也没有替换 `survey_a.glb` / `survey_b.glb`。设备锚点保持 v002。

下列镜头仍没有 720p/1080p、24 FPS 的 H.264 成片。调度器继续播放既有 320×180 技术样片，本轮没有把样片改称这些镜头。

| 剧本 | 候选镜头 | 状态 |
| --- | --- | --- |
| 星轨 | 开场、回声定位、导轨安装、信号交叉核对、机械锁定、列车接近、列车到站、绕行救援、直接归站 | missing |
| 灯塔 | 开场、灯光扫描、信号挑战与回信、信号锁定、时钟修复、潮汐验证、航路确认、即刻引航、等待潮汐 | missing |

音频同样缺失：雨、风、海浪、闸门、声呐、导轨、时钟、两套结局音乐。内容声明里的 WAV 仍是测试夹具，0.01 秒静音，不能当成正式音效。没有配音。

## 3. 新旧画面

v002 的三维站台和驾驶室仍是 [T17.3.6.2 的运行截图](t17-3-6-2/a-desktop.png)。那些图是 WebGL 画布，不是本轮底图。

本轮底图是二维环境层。生成器直接写出的文件是离线候选，例如 [星轨 A 原图](../../frontend/src/3d/assets/candidates/starline-a-platform.png)。下面八张是真实游戏路由 `/saves/save_one` 里 `.scene-stage` 的截图，Chrome 无头，视口 1280×800 和 390×844，并打开减少动态。SVG 机关仍盖在底图上。

| 画面 | 横屏 | 竖屏 |
| --- | --- | --- |
| 星轨 A | ![星轨 A 横屏](t17-3-6-6-r4/screenshots/starline-a-landscape.png) | ![星轨 A 竖屏](t17-3-6-6-r4/screenshots/starline-a-portrait.png) |
| 星轨 B | ![星轨 B 横屏](t17-3-6-6-r4/screenshots/starline-b-landscape.png) | ![星轨 B 竖屏](t17-3-6-6-r4/screenshots/starline-b-portrait.png) |
| 灯塔 A | ![灯塔 A 横屏](t17-3-6-6-r4/screenshots/lighthouse-a-landscape.png) | ![灯塔 A 竖屏](t17-3-6-6-r4/screenshots/lighthouse-a-portrait.png) |
| 灯塔 B | ![灯塔 B 横屏](t17-3-6-6-r4/screenshots/lighthouse-b-landscape.png) | ![灯塔 B 竖屏](t17-3-6-6-r4/screenshots/lighthouse-b-portrait.png) |

减少动态时，星轨 A 横屏仍能看见 `survey-gap`。没有新的剧情视频，所以没有单独的成片静帧。静态降级就是这层底图加原来的 SVG。

## 4. 分镜和音频清单

现有调度只绑定已授权 cue 和公共里程碑。星轨导轨安装仍用 `track-study.webm`。灯塔 L03/L05 仍用 `lighthouse-study.webm`。两段都是 320×180、24 FPS、3 秒、无声 VP9，状态保持技术样片。

本轮没有新增 `cue_id`，没有按点击播放成功动画，也没有把私人线索写进画面。代表镜头要等 R4.2：先确认播放器能否在不扩大受保护视频边界的前提下选择 MP4。不能解码的成片只留在工作目录，不能绕过授权发布。

## 5. 来源和授权

| 类别 | 数量 | 含义 |
| --- | ---: | --- |
| technical_sample | 16 | 12 个星轨 v001/v002 工程、贴图、GLB，加 4 个公开技术样片。旧台账写法分别是 internal prototype 和 publicly downloadable prototype |
| test_fixture | 53 | 双浏览器验收用的 1×1 PNG 和 0.01 秒 WAV。旧行未改 |
| production_candidate | 4 | 本轮四张底图 |
| approved | 0 | 没有权利人签核 |
| missing | 见第 2 节 | 新 GLB、正式镜头、正式音频 |

商业使用全部待确认。生成工具是 Pillow 12.3.0，不把脚本输出说成已取得完整版权。

## 6. 运行时

底图由游戏页按当前 `script_id` 和 `role` 引用。生产构建把四张 PNG 放在 `dist/assets`，不在 `sw.js` 预缓存里。四张合计 1,602,783 字节。页面一次只放一张。按 1280×720 RGBA 估算，解码约 3.5 MiB，低于手机低功耗档 24 MiB 的单项纹理上限。这不是整帧 GPU 占用。

v002 几何没有变：A 站台 13,378 三角面，B 驾驶室 8,722 三角面。Draw call 预算没有新的采样。

## 7. 四档性能

没有重跑 PC 高/标准、手机标准/低功耗的持续帧时。原因是几何、灯光和帧调度都没改，而且 R3 的恢复逻辑还不在这个基线里。不能用这四张底图代替真机 GPU 数据。首个可操作时间本轮没有新的计时样本。

## 8. SQLite 和 MongoDB

领域命令、存档和媒体发布协议没有改。本轮没有重跑两条剧本的双库通关。已有通关证据仍是 R1、R2 和灯塔验收，不在这里重复算作新结果。

## 9. 隐私

审计读取四张 PNG 的字节，确认没有 `track_1`、`track_2`、`track_3`、`blue_double`、`rescue_detour`、`return_station`、`站台检修`、`列车功率`。替代文字只描述环境，并写明不含编号、读数或落点。角色底图按当前角色选择。没有新增私有视频接口。

## 10. 本机验证

| 命令 | 结果 |
| --- | --- |
| `node node_modules/vue-tsc/bin/vue-tsc.js --noEmit` | 通过 |
| `node node_modules/vitest/vitest.mjs run` | 39 个文件，594 项通过 |
| `node node_modules/vite/bin/vite.js build` | 通过。游戏分包引用四张底图，壳预缓存不含这些 PNG 和 GLB |
| `uv run --locked python -m tests.performance_asset_audit` | 73 行指纹、构建产物和预缓存白名单通过 |
| `frontend/e2e/scene_candidates.py` | Chrome 八张游戏页截图，候选图可见且带 `production_candidate` |

GitHub CI 以本 PR 的 Checks 为准，这里不预先写成全部通过。

## 11. 人工审核

美术需要决定这些几何色块能否作为正式场景，或改由 Blender 出 v003。权利人需要确认 Pillow 脚本输出的使用范围。玩法和 QA 仍要看竖屏裁切后的机关是否好读。这些签核都还没有。

## 12. 下一阶段

写本节时，R4.2 需要播放器实际接受的视频封装、四个代表镜头的分镜，以及不包含私人答案的字幕。若本机仍没有 Blender，v003 模型继续记为阻塞，不另造空 GLB。当时还写着等 PR #83 合并后再做帧调度回归。PR #83 现已合并，这项等待不再是当前计划。

## 13. R4.1-R1 · 候选素材隔离

### 原审查问题

PR #84 已合并到 `97bba22`。它的四张底图会进入默认生产包，并且只按剧本和角色选择，不看内容版本。

### PR #83

2026-12-08 写本节时，[PR #83](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/83) 仍是打开状态，没有合并提交。当时只把工作分支快进到已含 PR #84 的 `codex/bootstrap@97bba22`，没有把 R3 帧调度算进那次验收。这不是当前状态。

### 构建开关

`VITE_SCENE_CANDIDATES=1` 才加载候选底图。默认生产构建不设置它。地址参数不能打开。开关是构建配置，只能用于受控内部预览，不能部署到正式公网。

启用后，页面显示「内部候选美术 · 尚未签核，不能用于正式发行。」只接受星轨 1.2.0 的 `survey`、`boarding`、`decision`、`completed`，以及灯塔 1.2.0 的 `calibration`、`repair`、`decision`、`completed`。1.0.0、1.1.0、未知版本和未知场景没有候选图。判断是完整字符串相等，不是前缀或大于等于。

受保护背景成功时，候选图不显示。受保护背景失败后，只有内部预览才落到候选图。候选图下载或解码失败时移除图片，天空和地面回到原 SVG，热点仍可点击。旧图片的失败事件带有过期票据，不会清掉当前图片。

### 两种构建

源文件台账仍是 73 行，四张图仍是 `production_candidate`，`approved` 仍是 0。默认 `frontend/dist` 不得包含这四张 PNG 或其 base64。`frontend/dist-candidates` 可以包含它们，但 `sw.js` 仍不预缓存。审计命令分别是：

```powershell
uv run --locked python -m tests.performance_asset_audit
uv run --locked python -m tests.performance_asset_audit --bundle candidates --dist ..\frontend\dist-candidates
```

第二条要先在 frontend 用 `VITE_SCENE_CANDIDATES=1` 构建到 `dist-candidates`。

### 浏览器与性能

`frontend/e2e/scene_candidates.py` 在 `VITE_SCENE_CANDIDATES=1` 的开发服务器上检查图片 `decode()`、1280×720、只请求当前角色的文件、1.0.0 不显示，以及 404 后 SVG 和回声闸仍在。`--release` 对着未设置该开关的开发服务器，确认 `?candidates=1` 也不会出图。生产包是否包含 PNG 以 `frontend/dist` 和 `frontend/dist-candidates` 的审计为准，不把这次浏览器夹具说成生产包预览。这些都是 HTTP/WS 夹具页面，不是真实双人后端通关。

没有重跑四档帧时，也没有手机 GPU 样本。新增底图只在内部预览构建下载，默认生产包不携带这 1,602,783 字节。不能因此说页面性能已经复验。

GitHub CI 以本轮 PR 的 Checks 为准。这里不预先写成全部通过。

剧情动画、音频、Blender v003 和权利签核都没有开始。T17.3.6.6 仍未完成。

## 14. R4.1-R1-R2 · CI 点击等待

[PR #85](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/85) 的 Actions `47998174956` 里，SQLite 双浏览器作业 `147246552092` 失败。步骤是 `python -m tests.starline_survey_browser --3d`。Playwright 已经点到「近端锚点」，然后等待一次文档导航，30 秒后超时。同一次提交在本机 Chrome 上走完 S02/S03 3D，约 40 秒通过。

这个按钮提交的是页内 HTTP 命令，不会打开新文档。修复是点击后不再等待文档加载，并断言地址没有离开当前存档。版本断言保持原样。组件卸载时作废尚未返回的候选图请求，避免旧结果写回已卸载的页面。

候选页浏览器测试进入 SQLite 验收作业：5218 端口开启 `VITE_SCENE_CANDIDATES=1`，5217 端口保持关闭。截图写到 CI 临时目录，不改仓库里的历史截图。两个进程在步骤结束时关闭。

写本节时 PR #83 仍未合并。后续 Actions [48057923904](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48057923904) 的 15 项检查通过，其中包括候选页两个端口和星轨 3D。那不是最新 Actions。人工审查当时仍未完成。

## 15. 与已合并的 R3 一起看断网恢复

PR #83 已随 `32510b8` 进入 `codex/bootstrap`。文档里早先写的「PR #83 尚未合并」只代表当时，当前状态以交接文件顶部为准。

Actions [48062273712](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48062273712) 的 SQLite 作业在断网恢复后等新的 WebSocket 进入 OPEN，30 秒超时。恢复器把 `pagehide` 记成页面已冻结，只有 `pageshow` 才会清掉。无头浏览器把页面放到后台时可能只发 `pagehide`，重新聚焦不再发 `pageshow`。于是页面已经可见，`online` 仍然认为自己被冻结，不会重连。

可见文档现在会清掉这个过期标记。文档仍处于隐藏时，恢复继续暂停。测试仍要求真实应用拉起新的 OPEN 连接，并在超时前打印隐藏状态、在线状态和 socket readyState，不记录账号或线索。R3 报告里的 GPU timer、真机和 p95 差距保持原样。

## 16. R4.1-R3 · 三次恢复与联合核对

同一星轨 3D 会话现在连续做三次断网和恢复。第一轮仍由列车端发布一次施工位置，随后两轮不再提交命令。每一轮都从上一轮已经打开的真实连接开始，确认旧连接关闭、页面可见、新连接由应用自己打开，并且进度停在第 22 步。本机命令 `uv run --locked python -m tests.starline_survey_browser --3d` 打印了 “three consecutive WebSocket recoveries passed”。Actions [48074490489](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48074490489) 在更早的「桥侧锚点」停下：三维画面持续变化，Playwright 一直等按钮稳定。测试改为调用按钮自己的点击处理，版本核对不变。

Actions [48065938802](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48065938802) 在这次改动之前为 15/15。默认生产包不含四张候选 PNG。内部候选包含这四张，PWA 不预缓存。台账 73 行，`approved` 为 0。

联合采样使用 Edge 158.0.4370.61、`STARLINE_NATIVE_GL=1`、四档各 15 秒、横竖屏。适配器是 ANGLE / D3D11 / NVIDIA GeForce RTX 4060 Laptop GPU。`gpu_ms` 仍是空。升档和降档都是 0。PC 档绘制 p95 为 16.8 ms，手机档为 33.5 ms，仍比 16.7 / 33.3 ms 的严格目标高约 0.1–0.2 ms。桌面横屏的有效 DPR 约 1，竖屏更高；这是桌面 GPU 上的视口模拟，不是 iPhone 或 Android。这次采样不替换 [R3 原始记录](t17-3-6-6/r3-edge-after.json)，也不把持续帧时验收改成通过。

## 17. 当前验收

PR #83 已合并至 `32510b8`。PR #85 的代码验收头是 `0c9a5f4`。该提交的 [Actions 48076571208](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48076571208) 为 15/15。SQLite 专项里的星轨 3D 测试包含同一会话的三次连续断网恢复，并且通过。MongoDB 双浏览器测试通过。默认生产包不包含四张候选 PNG。候选构建审计通过。PWA 不预缓存这些 PNG。四张底图仍是 `production_candidate`，`approved` 仍是 0。

PR #85 尚未合并。下面这些不能因为 CI 全绿而勾成完成：版权签核、Blender v003、正式剧情视频、正式音乐和音效、iPhone 与 Android 真机、GPU timer、四档持续帧时，以及 p95 严格目标。R4.2、R4.3、R4.4 仍是独立任务。T17.3.6.6 整体仍未完成。

## 18. R4.1-R4 · 核对超时后的握手鉴权

`5f06eb5` 的 [Actions 48102296594](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48102296594) 是 cancelled，不是通过。SQLite 作业停在素材指纹检查，三次恢复没有执行。`0c9a5f4` 的 15/15 也不能代替这之后的提交。

先前的 4 秒超时没有清除 `needsVerification`，`connect()` 仍拒绝建立 WebSocket。测试只看到 HTTP `read()`，不能证明套接字恢复。

现在的契约是：

- `verify()` 返回 false：会话被明确拒绝，不打开套接字，按原间隔再核对。
- `verify()` 超过 4 秒：这不是通过，也不是拒绝。只允许打开一条 WebSocket。服务端在 `accept` 和发送快照之前用 Cookie 鉴权。未认证连接以 4401 或 4403 关闭，不发送快照。
- 只有收到服务端初始快照，才把这次握手视为鉴权成功并清除 `needsVerification`。
- 4401、4403、4404 停止恢复，不再连接。
- `stop()` 之后不再连接。隐藏页面在网络恢复时不连接。
- 旧套接字的迟到快照不能写入新连接。

`save_socket()` 先 `authenticate`，再读取存档，然后才 `accept` 并发送快照。单测用模拟套接字检查：超时后出现新的 `WebSocket`、快照写入、拒绝码不写入快照、明确失败不建连、关闭后可换新连接、`stop()` 和隐藏页面不再连接。本机 Chrome 的 `python -m tests.starline_survey_browser --3d` 再次打印三次连续恢复通过，且没有额外发布命令。

默认生产构建审计通过，包内没有四张未签核 PNG。`VITE_SCENE_CANDIDATES=1` 的候选构建审计通过，Service Worker 不预缓存这些 PNG。台账仍是 73 行，四张仍是 `production_candidate`，`approved` 仍是 0。

提交 `a8e8b75` 的 [Actions 48298495538](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48298495538) 是 14/15，不是通过。前端单测、TypeScript、生产构建、全量 pytest、Ruff、uv lock、WebSocket loopback、MongoDB 仓储、MongoDB 双浏览器、Windows Local Demo、HTTPS/WSS 都成功。SQLite 作业里，`starline_survey_browser --3d` 打印了三次连续恢复通过；随后的 `--lost-install-response` 在同一次恢复等待超时。诊断是 `me: 200`，页面可见且在线，套接字仍是 `[3, 3, 3, 3]`，关闭码 `[1005, 1005, 1005, 4408]`。这一步没有新的 WebSocket。

记录上述结果的文档提交 `fa87d38` 对应 [Actions 48301130646](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48301130646)，15 项全部成功。其中 SQLite 双浏览器包含三次连续恢复、丢安装响应、候选构建审计和 Service Worker 缓存检查。MongoDB 双浏览器也成功。这次 15/15 不能回溯成 `0c9a5f4` 或 cancelled 的 `48102296594`。

## 19. R4.1-R5 · 真实浏览器握手

认证失败仍然发生在 `websocket.accept()` 之前。ASGI 拒绝 HTTP 升级，真实 Chromium 的 `CloseEvent.code` 是 **1006**，不是 4401。Python 测试客户端仍能看到 4401，因为那是协议关闭码，浏览器不会把它暴露成握手失败的 CloseEvent。不可信 Origin 同样不 `accept`，Chromium 也是 1006。正确 Cookie 会打开连接并收到存档快照；客户端主动关闭时本次观察到的代码是 1005。伪造、过期、撤销的 Cookie 都没有收到任何消息。

前端不把所有 1006 当成网络故障：

- 套接字曾经 `OPEN` 再出现 1006：普通断线，按原退避重连。
- 从未 `OPEN` 的 1006：先做 HTTP 身份核对。401 停止私人访问，不再建连。传输失败只退避，不注销。核对超过 4 秒时，握手回退最多两次。
- 4401、4403、4404 仍然直接停止。

真实 Chromium 验收是 `python -m tests.websocket_handshake_browser`。本机和 [Actions 48323683522](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48323683522) 都看到：有效 Cookie 打开连接并收到快照，客户端主动关闭码是 1005；伪造、过期、撤销 Cookie 和错误 Origin 的 `CloseEvent.code` 都是 1006，消息为空。页面内三次断网恢复没有提交游戏命令。401 后出现“会话已失效”。挂起的 `/api/me` 新增套接字不超过两条。

该 Actions 不是 15/15。握手测试通过后，`starline_survey_browser --3d` 仍在恢复等待超时。诊断是 `me: 200`，套接字 `[3, 3, 3, 3]`，关闭码 `[1005, 1005, 1005, 4408]`。四张候选图仍是 `production_candidate`，`approved` 仍是 0。

## 20. R4.1-R5 · 最终验收补丁

[Actions 48326930767](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48326930767) 对应原提交 `840086c`，15/15。原用例在 401 后挂起核对，只检查连接数上限。该结果允许零次尝试，不能证明回退分支已执行。

各认证场景现在使用独立会话。Chromium 先确认应用已收到该存档快照，再挂起真实 `/api/me`。有效 Cookie 的两次带查询参数握手都由 FastAPI 在升级前拒绝，Chromium 各收到 1006，均无快照。继续等待核对截止时间，连接数仍为 2。恢复 HTTP 200 后，新连接收到合法快照。另一次已打开连接断开后，应用先遇到真实 1006，再由 HTTP 200 核对并重新接收快照。离开游戏到书架后观察 16 秒，新增连接和存档轮询均为 0。

撤销使用原来有权限的 Cookie，真实 `DELETE /api/sessions/current` 返回 204。恢复时 1 次握手收到 1006，核对返回 401，私人存档从页面消失。之后 16 秒内没有新增连接或存档轮询。伪造、过期及错误 Origin 分别得到 1006 且无快照，错误 Origin 用例的 Cookie 在尝试前后均能从允许的 Origin 读取快照。

恢复专用核对保留当前控制器和会话租约，命令仍受恢复状态约束。真实 401 清除身份和私人数据，跨账户或租约变化仍使旧异步结果失效。HTTP 200 重置未打开连接的回退额度，传输退避仍持续到合法快照到达。传输故障保留账号，挂起期间仍只有两次尝试。

本机完整前端 621 项通过。Windows Chromium 把星轨 S03 的三次连续断网恢复完整跑了两遍，两次均恢复到版本 23。历史 SQLite 超时保留在上节，重复通过无法判定时序波动已消除。最新代码的完整后端和双仓库证据以 [PR #85 的 Checks](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/85/checks) 为准。
