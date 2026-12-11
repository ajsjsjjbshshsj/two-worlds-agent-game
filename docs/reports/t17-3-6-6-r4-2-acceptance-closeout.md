# T17.3.6.6-R4.2 · 候选镜头验收收口

复核日期为 2026-12-11。范围是《末班星轨》和《跨时灯塔》1.2.0 的四段 R4.2 候选镜头、播放器、分发隔离和发布门槛。复核前本地工作区干净，本地 HEAD 与 [PR #86](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/86) 的实现提交 `aa51678e82dd4c2ba7de793b1ee6002d6368999b` 一致。PR 处于开放草稿状态，目标为 `codex/bootstrap`，审查线程为 0。该实现提交的 [GitHub Actions 48572074904](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48572074904) 为 15/15 通过。本文档提交的检查以 [PR Checks](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/86/checks) 为准。

## 1. 媒体、字幕与工程

| 镜头 | 状态 | 时长 | MP4 字节 | WebM 字节 | PNG 字节 | 字幕时间段（秒） |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `rail_join` | `passed` | 7 s | 2,213,760 | 1,775,141 | 1,077,536 | 0.7–2.9，3.7–6.7 |
| `homecoming` | `passed` | 9 s | 1,923,832 | 1,325,226 | 1,041,341 | 1.0–3.8，5.0–8.7 |
| `signal_lock` | `passed` | 7 s | 494,723 | 118,944 | 658,651 | 0.7–3.2，3.9–6.8 |
| `guide_ship` | `passed` | 9 s | 839,583 | 289,640 | 708,828 | 1.0–3.9，5.2–8.7 |

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| 视频规格 | `passed` | FFprobe 8.1.1 检查实际文件。MP4 为 H.264 faststart，WebM 为 VP9。八份视频均为 1280×720、24 FPS、yuv420p、SDR BT.709 三项色彩标签齐全，只有一条视频流。最大 2,213,760 B，小于 4 MiB。 |
| 海报与中文字幕 | `passed` | 四张 PNG 均为 1280×720。字幕 JSON 有中文正文、替代文字和镜头时长，时间段有序、无重叠且在片长内。Chromium 寻址后断言画面已解码、字幕匹配，并在横竖屏截取画面。 |
| 候选声轨 | `not_applicable` | 四份成片及其兼容版无音轨，R4.2-R1 的候选分支也保持 `audio` 为 `undefined`。角色专属附加媒体仍通过既有非候选路径检查。 |
| 可编辑工程与来源 | `passed` | Blender 4.3.2 以禁用自动运行模式打开四份 `.blend`，均有活动相机及 3–5 个动画动作，帧范围与片长一致。文件清单、链接库、外部图片、声音、文字对象与内嵌文本均为空。制作脚本与 20 项候选资产的大小及 SHA-256 可追溯。仓库记录声明原创制作，未记录使用第三方模型、字体、音频或贴图。该检查覆盖提交内容和来源记录。 |
| 默认构建与缓存边界 | `passed` | 默认和候选包均重新构建。93 项台账审计通过。默认包排除四个镜头的新媒体和字幕，候选 Worker 同样排除它们的预缓存。候选包内公共画面可被可访问该包的用户取得，角色私有附加媒体仍经受保护接口。 |
| 美术、版权及正式批准 | `pending` | 未发现人工美术签核或签署的商用授权。台账 93 行中 24 行为 `production_candidate`，其中本轮 20 行、R4.1 四行，`approved = 0`。四份工程的技术完整性有证据，权利与美术审核留待签核。 |

分镜、播放器截图和制作复现命令见[候选成片报告](t17-3-6-6-r4-2-cinematic-assets.md)。来源记录见[制作清单](../../art-src/cinematics/manifest.json)和[资产台账](t17-3-6-6/asset-ledger.csv)。

## 2. 播放器与 A/B 隔离

| 检查 | 状态 | 实际证据及边界 |
| --- | --- | --- |
| H.264 / VP9 原生播放 | `passed` | 本轮 Windows Chromium 151.0.7922.34 通过 17 次真实解码，包括一次模拟 H.264 能力不可用后使用原生 VP9。所有样本使用实际成片。 |
| 静态降级 | `passed` | 同一真实浏览器跑过减少动态效果、HTTP 404 取流失败及解码失败。均显示 720p 海报和文字，可继续游戏。 |
| 正常结束、跳过、断网 | `passed` | Chromium 直接断言旧视频暂停并清除 `src`，恢复页无历史镜头重播。该断言覆盖播放器清理，浏览器的视频解码缓冲区占用未测。 |
| 离页和切换存档/角色 | `passed` | Chromium 测试检查离页及换档/换角色后旧播放器消失。Vitest 直接检查卸载、角色变更、迟到异步媒体撤销。跨文档 Chromium 用例只观察旧播放器消失及无重播，具体释放路径另由组件测试覆盖。 |
| 真实 A/B 权限 | `passed` | 实现提交 CI 的 SQLite、MongoDB 双浏览器用例均通过，本轮另跑本地 SQLite。`catalog.ts` 检查存档、角色、场景、剧本版本、接受版本和授权 cue。测试覆盖归站/引航的负例、角色切换及跨角色受保护请求返回 404。候选视频和海报是两个角色共享的内部评审资源。 |
| 设备差异 | `blocked` | Chromium 的 1440×900、1280×800、430×932、390×844 已实测，后两种为桌面视口。当前无可用 macOS Safari、iPhone 或 Android 真机测试端。其他浏览器实际解码、真机横竖屏、断网恢复与稳定性证据待补。 |

阅读顺序为[服务端确认与角色映射](../../frontend/src/3d/cutscenes/cinematic-events.ts)、[播放器资源生命周期](../../frontend/src/3d/cutscenes/CutscenePlayer.vue)、[原生暂停和清空](../../frontend/src/3d/cutscenes/media-player.ts)，然后看[浏览器专项](../../frontend/e2e/cinematic_candidates.py)。

## 3. 四档性能

下表为本轮一次 Windows Chromium 短采样，星轨 A/B 与实时 3D 同时运行，镜头为 `rail_join`。页面就绪从打开存档到演出组件和权威快照基线就绪，用作首次可操作的代理指标。首帧从夹具送达连续确认快照到 `requestVideoFrameCallback`。p95 取播放期间 24 个页面 RAF 间隔。堆为 DevTools Protocol 在播放前、中、后三次记录的 JS `usedSize`，传输值为媒体响应实际编码载荷。其他镜头的默认画面和初次评审原始样本仍可从[实现提交的 Chromium 记录](t17-3-6-6-r4-2/chromium-samples.json)复核。

| 档位 / 角色 | 就绪 ms | 首帧 ms | 播放中 RAF p95 ms | JS 堆前/中/后 MiB | 视频传输 B |
| --- | ---: | ---: | ---: | --- | ---: |
| PC 高 / A | 515.5 | 332.7 | 33.4 | 12.69 / 9.91 / 11.59 | 2,213,760 |
| PC 高 / B | 533.3 | 459.7 | 50.1 | 11.90 / 9.78 / 11.20 | 2,213,760 |
| PC 标准 / A | 426.9 | 229.1 | 33.4 | 12.80 / 9.83 / 11.83 | 2,213,760 |
| PC 标准 / B | 436.8 | 275.3 | 33.4 | 12.19 / 9.78 / 11.21 | 2,213,760 |
| 手机标准 / A | 468.8 | 84.1 | 16.8 | 12.19 / 9.19 / 10.48 | 2,213,760 |
| 手机标准 / B | 432.7 | 82.0 | 16.8 | 11.38 / 9.27 / 10.27 | 2,213,760 |
| 手机低功耗 / A | 439.6 | 74.9 | 16.7 | 11.57 / 9.37 / 10.29 | 2,213,760 |
| 手机低功耗 / B | 280.9 | 51.1 | 16.8 | 10.50 / 9.41 / 10.20 | 2,213,760 |

| 门槛 | 状态 | 结论 |
| --- | --- | --- |
| PC 高与 PC 标准，页面短样本 | `failed` | 本轮两档桌面播放期间的 RAF p95 均超 16.7 ms。前轮原始数据同向。同配置的 Chromium 独立探测显示 ANGLE SwiftShader。真实独显持续性能仍无结论。 |
| 两种手机画质选项，桌面短样本 | `passed` | 桌面 Chromium 中的两个选项均完成采样与播放，页面 RAF p95 为 16.7–16.8 ms。此项只覆盖桌面模拟视口和短窗口。 |
| GPU 实际帧耗时 | `blocked` | 当前 Chromium 的 SwiftShader 探测没有暴露 `EXT_disjoint_timer_query_webgl2`，未采集有效 GPU 时间查询。记录中的 RAF 是页面回调间隔。Blender 离线渲染用过 RTX 4060 Laptop，该记录只覆盖离线制作。正式测量需要可识别的硬件渲染器与有效计时路径。 |
| 四档持续性能、长时间播放内存 | `pending` | 没有每档十分钟的持续数据。三次短堆快照不能判定泄漏，也不覆盖原生解码器或显存。原有 60/30 FPS 与 16.7/33.3 ms 目标保留。 |

## 4. 自动化结果与复现

| 检查 | 状态 | 本轮证据 |
| --- | --- | --- |
| 前端检查与两种构建 | `passed` | 本机 `npm run typecheck`、`npm run test:unit` 625 项、默认及候选生产构建。 |
| 素材和缓存清单 | `passed` | 本机默认、候选各跑一次 `tests.performance_asset_audit`，均核对 93 项。 |
| 浏览器专项与 SQLite 双人 | `passed` | 本机候选 Chromium 17 次解码、6 种生命周期，星轨和灯塔 SQLite 双人轨迹。 |
| 完整 CI | `passed` | 实现提交的 15 项全部通过，Linux 全量 pytest 2,033 通过、0 失败、1 警告，含真实 MongoDB 双人、SQLite 双人、HTTPS/WSS、PWA 和 Windows 原生 Demo。 |
| 本轮本地 MongoDB 重跑 | `blocked` | 本轮检查时 Docker Linux 引擎管道不可用。MongoDB 结论引用实现提交的 GitHub 双人作业证据。 |

安装 Playwright Chromium 后，在两个 PowerShell 终端中分别运行以下命令。本地浏览器夹具自行提供快照，无需对外暴露候选素材。输出包含 `chromium-samples.json` 与八张截图，`work/` 中的新复验输出不进入 PR。

```powershell
# 终端 1，从仓库根目录运行
Set-Location frontend
$env:VITE_CINEMATIC_CANDIDATES='1'
npm.cmd run dev -- --port 5229 --strictPort

# 终端 2，从仓库根目录运行
Set-Location backend
$env:LAYOUT_BASE_URL='http://127.0.0.1:5229'
$env:CINEMATIC_EVIDENCE='../work/r42-closeout-browser'
$env:CINEMATIC_3D_MATRIX='1'
uv run --locked python ../frontend/e2e/cinematic_candidates.py
$env:VITE_CINEMATIC_CANDIDATES='1'
uv run --locked python -m tests.starline_endings_browser --storage sqlite
uv run --locked python -m tests.lighthouse_cutscene_browser --storage sqlite
```

## 5. 正式发布前的剩余门槛

| 谁负责 | 状态 | 操作与验收证据 |
| --- | --- | --- |
| 验收人和设备持有人 | `blocked` | 在可访问且经授权的内测 HTTPS 地址打开同一已记录 SHA 的候选构建。用 macOS Safari、iPhone Safari、Android Chrome 各走两个角色及四个触发点。记录型号、系统、浏览器版本、实际媒体 URL 后缀和解码、横竖屏、字幕时间、静态替代、自然结束与跳过。每台手机至少十分钟。每两分钟记录掉帧、内存、所选档位、热状态。切后台、断网、重连和换角色后记录确认版本，检查历史演出未重播。每条记录附时间、操作或脱敏截图。无指标时填 `pending` 或 `blocked` 并写明原因。 |
| 性能验收人 | `pending` | 对每档和 A/B 运行持续样本，至少十分钟，记录冷启动与热启动、实际点击首次有效操作、首帧、页面及渲染提交时序、编码载荷、播放前后和各段内存、WebGL 恢复与画质切换。使用设备开发者工具检查 JS 堆和进程内存。在支持 `EXT_disjoint_timer_query_webgl2` 的浏览器用独立采集在渲染提交周围记录异步 GPU 查询结果，剔除 disjoint 窗口，或导出可归因的硬件分析器轨迹。记录型号、驱动、渲染器、设备与采样窗口。分别报告 CPU、页面 RAF、GPU 绘制与视频解码。按既有预算复核 PC 超目标和历史 WebGL 上下文释放偶发超时。工具无有效 GPU 数据时保持 `blocked`。 |
| 美术与玩法负责人 | `pending` | 逐镜审看构图、转场、色彩、动作与叙事，验证 A/B 各自可读性、事实一致、私人线索及未选结局不出现在候选镜头。用镜头 ID、资产哈希、审核人、日期和意见记录签核。 |
| 素材权利人与发行负责人 | `pending` | 逐项核对作者、工程、使用范围及像素/音轨来源。留存明确覆盖商用和分发的署名授权、版本、对应 SHA-256 和日期。之后按项目流程签核并复查默认包、缓存及候选素材正式发布范围。涉及角色私有视频时先验收受保护分发，当前内部公用构建不能充当该路径。 |

设备记录建议采用 `提交 / 日期 / 设备与浏览器 / 角色与镜头 / 网络与方向 / 实际编码 / 步骤和结果 / 证据 / 状态 / 负责人`。Mac Safari 兼容性、两类手机持续体验、PC 帧时间、GPU 实测及人工签核均需独立记录。

**最终结论**　R4.2 内部候选交付 `passed`。正式发布整体验收 `blocked`，外部真机及人工签核仍缺，桌面模拟的 PC 短样本还有超标。R4.3 的下一阶段目标为环境音、装置反馈与音乐候选，等待用户另行授权。

## 6. R4.2-R1 · 候选视频保持无声

本次从 `c93c6c48b2cbd76597725b75b0f05a2f70dbfab8` 继续，验收的实现 SHA 为 `75c000375f541905dfac38c287bfaab145e67389`。[实现提交 CI](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/48723968452) · [PR #86 最新提交与 Checks](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/86/checks)

| 检查 | 状态 | R1 证据 |
| --- | --- | --- |
| 故障复现 | `failed` | 修复前，真实 Chromium 在候选导轨接通镜头中收到 A 的非空 cue，发起 `rail_connection` 请求，夹具拒绝请求后显示「演出声音暂不可用。」回归断言因此失败。正式接口对缺失文件返回 `503 CONTENT_UNAVAILABLE`，最终回归夹具按该错误模拟。`signal_lock`、`guide_now_voice`、`departure_horn` 也只有制作声明或测试合成字节。 |
| 候选无声策略 | `passed` | `cutsceneMedia()` 先确认当前角色的 cue，再从候选清单返回视频、海报和字幕。该路径的 `audio` 为 `undefined`，播放器无需请求或显示声音按钮。旧演出仍使用原有附加音频路径。 |
| 四段回归与释放 | `passed` | 浏览器夹具读取 1.2.0 的实际 cue 声明，四镜头双方的 `cue.assets` 均非空，包括尚无音频文件的 SFX/旁白、B 的环境音及归站角色海报。测试断言无相关音频请求、无按钮、无错误提示，核对字幕同步、两种视频编码、海报降级、跳过、自然结束及恢复后无历史重播。四镜头分别执行减少动态、取流失败、解码失败、断网、换档切角色、离页。路由切换留在同一文档，直接检查旧视频暂停且 `src` 清除。 |
| 非候选音频及 A/B 权限 | `passed` | 默认开关下 625 项 Vitest 通过。本机真实 SQLite 使用两个登录上下文跑通旧星轨演出，A 从受保护接口取得测试音频并同步字幕，B 为静态且跨角色请求返回 404。候选开关下本机两剧本的真实 SQLite 双人轨迹亦通过。 |
| 构建、默认离线与缓存 | `passed` | TypeScript、Prettier、默认及候选生产构建、两次 93 项资产与 Worker 审计通过。真实 Chromium 的默认生产预览验证离线启动与 Cache Storage 隔离。默认产物排除候选文件，候选 Worker 排除其字幕及素材。 |
| Chromium / Chrome / Edge | `passed` | Playwright Chromium 151 实测 20 次解码和 24 种镜头/生命周期组合，含四档短采样。Windows Chrome 158.0.8127.108、Edge 158.0.4370.61 各实测 12 次解码、24 个组合，均实际解码四份 MP4 与四份 VP9。下方记录包含所用浏览器版本、文件 SHA-256、资产引用、音频请求列表和旧视频释放结果。 |
| 本地 MongoDB | `blocked` | 本轮启动 Docker Desktop 超时，本地未连接 MongoDB。 |
| 实现提交 CI | `passed` | Actions `48723968452` 首轮 15/15 通过，包含真实 MongoDB 和 SQLite 双人候选验收、默认 PWA 离线启动及两个资产审计。Linux 全量 pytest 为 2,033 通过、0 失败、1 条警告。收口文档后续提交的 SHA 和实测结果见 PR 最新 Checks。 |

[Windows Chrome 与 Edge 可复核证据](t17-3-6-6-r4-2/desktop-codec-r1.json) · [受保护媒体错误与权限契约](protected-media.md)

按第 4 节启动候选 Vite 后，在运行浏览器脚本前分别设置 `CINEMATIC_BROWSER_CHANNEL=chrome` 和 `CINEMATIC_BROWSER_CHANNEL=msedge`，各使用一个 `CINEMATIC_EVIDENCE` 输出目录。两次输出的 `chromium-samples.json` 可按浏览器版本、编码文件 SHA-256 和音频请求列表对照。需复现四档窗口时，使用 Playwright Chromium 并设置 `CINEMATIC_3D_MATRIX=1`。

**资产复核**　四份实际交付的 `.blend` 与 16 份视频、海报及字幕文件是内部候选。台账的 53 条 `formal file absent; metrics describe synthetic fixture` 为测试合成字节测量，正式媒体仍缺。包括 `signal_lock` 和 `guide_now_voice` 等声明的许可未取得。台账和素材字节均与 R1 基线一致，`approved = 0`。真机、桌面两档性能、GPU 实际帧耗时、四档十分钟、美术审核及商用版权签核状态继续以第 3 和第 5 节为准，正式发布仍为 `blocked`。

## 7. R4.2 · 本地试玩后续复核

| 验收项 | 状态 | 可复核证据 |
| --- | --- | --- |
| NPC 与分级提示 | `passed` | 游戏页移除旧原型说明，页头下可打开「询问潮汐记录员」。SQLite、MongoDB 的 API 测试核对个人 `talk` 动作、当前场景提示、Demo 固定回复及对话隔离。真实浏览器点开面板，验证提示 1 和提示 2 依序可读。通关后禁用提问。 |
| Vite manifest | `passed` | 旧开发服误返回 `text/html`。`tests.starline_local_demo --cinematics` 对 Vite 实测 `GET` 返回合法 JSON 和 `application/manifest+json`，`HEAD` 无响应体，首页提供 manifest 链接。 |
| 生产 nginx 静态响应 | `passed` | 隔离 nginx 1.27.5 实测 manifest 返回 200、`application/manifest+json`。客户端请求 `br, gzip` 时返回 gzip 和 `Vary: Accept-Encoding`。当前 nginx 未配置 Brotli。实际响应包含 `manifest-src 'self'` 及摄像头、麦克风、定位、支付、USB 权限限制。部署 smoke 覆盖同一契约。 |
| 双侧动态 `signal_lock` | `passed` | Windows 的两个独立 Chromium 上下文都设为 `no-preference`，走真实 SQLite 游戏轨迹。v11 的 A、B 角色均解码出 1280×720 帧，按视频时钟核对中文字幕，自然结束后释放视频。B 在 v26 也实际解码 `lighthouse-study.webm` 并可跳过。 |
| 旧 WebM 失败降级 | `passed` | 旧资源的 Range 请求返回 `206 video/webm`。`tests.lighthouse_cutscene_browser` 受控中断请求，Chromium 记录 `net::ERR_FAILED`，B 侧显示静态海报。Vitest 另验证切到减少动态效果后，旧播放 Promise 的 `AbortError` 不会显示失败提示。 |
| 用户遇到的间歇性失败 | `pending` | 在未注入故障的双人轨迹中没有收到该错误。受控失败无法确定原始根因，现有播放器实现保持原样。需要用再次出现时的浏览器网络日志区分加载失败与播放取消。 |

本机前端 625 项 Vitest、TypeScript、格式检查及默认、候选两种构建通过。`pytest tests/domain/test_projection.py tests/api/test_dialogue.py -q` 共 120 项通过。最新远端检查见 [PR #86 Checks](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/86/checks)。正式发布门槛见第 5 节。
