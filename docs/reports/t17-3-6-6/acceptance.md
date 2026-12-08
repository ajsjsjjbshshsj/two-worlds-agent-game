# T17.3.6.6 · 两部剧本的量产前验收

基线为 PR #77 的合并提交 `17ecd04`。本次审查对象是两部剧本的 **1.2.0**。可开启内部技术试玩。正式试玩仍缺星轨可达结局、正式媒体权利文件、实机性能数据和三方签核。

## 资产、来源与发行

[逐项台账](asset-ledger.csv) 以剧本、内容版本和 asset_id 定位一行。69 行覆盖 12 个星轨美术工程、纹理及模型文件，4 个播放器文件，以及实际双浏览器验收生成的 53 个角色或公共媒体文件。空的分辨率、帧率等列表示相应媒介没有该属性。程序化设备运动由 `starline-effects.ts` 和角色投影驱动，GLB 中没有动画轨。灯塔使用 SVG、原生视频和静帧，未发现灯塔 GLB。

|资产组|实际交付物及来源|公开发行决定|
|---|---|---|
|星轨站台 A、驾驶室 B|2 份 GLB、4 个 Blender 工程、6 张源贴图。实物哈希逐条匹配美术源清单，保留 v001/v002、导出脚本与作者记录|许可证限定内部评审。提交源工程证明来源，商业发行授权待权利人签署|
|星轨接轨、灯塔扫光|各一段 320×180、24 fps、3 秒无声 VP9 和一张首帧 PNG。WebM 分别为 8,066 字节和 4,914 字节，精确数见台账。查阅源报告，解码查看两片全部 144 帧及两张海报。画面为钢轨、灯光和塔影，均无字幕轨、音轨或观察值|可在内部前端作为可下载的公共样片；正式发行前须审定片源、海报及授权，可选择重制|
|灯塔角色静帧、扫描音及其他媒体|28 个内容声明。双浏览器用临时发布包；其中 `scan_ready` 是 B 在 repair 的授权音，实测夹具为 204 字节、0.01 秒单声道 PCM 静音|全部仅限测试，须替换并分别核实音效、旁白和图片权利|
|星轨背景、接轨等媒体|25 个内容声明。测试图为 1×1 PNG，测试音为 WAV。目录记录夹具实测大小、哈希及声明人群；正式文件尚缺|全部仅限测试，正式文件、作者及授权待补|

两份剧本在本审查范围内，**获得正式公开发行签核的资产为 0**。台账中角色字段描述用途；任何人能从前端包下载两侧 GLB 和公共样片。两份模型此前审过节点、材质、纹理、Extras、PNG 元数据、二进制及画面。本次与已审 SHA-256 相同，继续由 GLB 专项从真实 accessor、内嵌 PNG 和绘制统计检查预算。私有线索、角色静帧、扫描音沿用服务端投影与媒体端点。没有私有视频发行入口。

## 双人综合验收

|轨迹|可观察结果与限制|
|---|---|
|灯塔 1.2.0，SQLite / MongoDB|两个独立 Chromium 登录上下文，各自走 L03 挑战、回信、锁定和 L05 潮汐范围、复扫、断电、恢复、航路确认。分别完成 `guide_now`、`wait_tide`，均在 v28 恢复一致结果。Mongo 路径显式选择真实仓储，同一临时数据库还须查得两份 v28 灯塔存档|
|媒体与恢复|A/B 反向读取对方受保护媒体得到 404。实际播放器显示时码字幕，播放授权音、自然结束及手动跳过；拒绝视频下载后显示静帧。断网、页面离开/恢复、刷新、切档和换角色后核对旧元素暂停并释放 src、Blob URL 失效、旧回调无效、旧事件未重放。后台事件和断网由浏览器自动化触发，手机 OS 回收仍需真机|
|星轨 1.2.0|独立 A/B 完成 S02/S03，安装导轨到 v23。A 可播放授权音，B 静态模式无权下载该音。现有领域测试要求拒绝 `dispatch_train`；本版动作清单在 `install_rail` 结束。虽然内容声明有结局，两种结局均无法经本版游戏指令到达。完整通关验收阻塞，不能用旧版成绩替代|
|旧版兼容|T16 双浏览器另走 1.0.0 双剧本、不同存档和角色的通关、重连与恢复路径。两份剧本 1.2.0 的结果按上两项独立判定|
|隐私与缓存|核对应用调用 console 的 CDP 参数预览，检查受保护媒体 URL、剧本线索正文和文字稿；计数失败仅报告命中。浏览器自身网络面板可见本人请求的 URL，访问仍需当前有效 Cookie 和角色授权。实时 Cache Storage 检查使用生产构建、真实 worker 及显式私有 HTTP 夹具，逐资源验证指纹、缓存头和合成隐私标记。资产审计同时核对实际构建的预缓存清单|

## 三方签核

|负责人|本轮可审证据|签署状态及放行条件|
|---|---|---|
|美术|源工程与指纹、电影样片逐段检查、既有 A/B 横竖构图截图、静帧替代|待签。分别确认视角一致性、竖屏裁切、低档可读性，逐行补齐权利证明和正式导出物|
|玩法|灯塔两个 v28 结局，星轨 S03 v23、跨角色媒体拒绝、切档恢复及旧版完整轨迹|待签。负责人须验看两角色可读性与谜题保密，确认星轨 1.2.0 的后续可达流程|
|QA|[四档预算与手机记录](performance.md)、SQLite/Mongo 同轨迹、真实浏览器资源回收、PR 检查|待签。两类手机各完成十分钟、记录帧时及后台恢复，复核超目标窗口和正式片源|

## 本机执行记录

|执行|结果|
|---|---|
|frontend 的 `npm run typecheck`、`npm run test:unit`、`npm run build`、`npm run format:check`|通过。34 个测试文件、577 项单测，默认生产构建包含两段可公开下载的技术样片|
|backend 的 `python -m tests.lighthouse_cutscene_browser --storage sqlite` / `--storage mongo`|Windows Edge/Chrome + SQLite、Windows Chrome + MongoDB 8.0.34（及 CI Mongo 7.0.48），各通过两个 v28 结局；Mongo 使用回环地址和一次性专库|
|backend 的 `starline_cutscene_browser`（含 `--interrupt`）、`starline_survey_browser`、`starline_echo_browser` 与 4 档玩家页面采样|Windows Chrome + SQLite 通过；[玩家页面采样](pc-player.json) 24 条覆盖 4 档视口模拟、首操作、页面 RAF 与视频下载零报错|
|frontend 的 `e2e/t16_dual_browser.py`、`e2e/pwa_cache.py`|Chrome + SQLite 旧版 17 项综合检查通过；Edge 真实 worker 与 Cache Storage 检查通过|
|`python -m tests.performance_asset_audit`|正式发布目录与草稿文件状态、69 行指纹、两条纯视频流、构建包实物及 SW 预缓存白名单通过|
|Ruff 与 Git|源码、后端测试及前端 Python 采样脚本共 188 个文件通过 Ruff lint / format，`git diff --check` 通过|

## 阅读与复验

1. 从 [资产审计](../../../backend/tests/performance_asset_audit.py) 的 `inventory` 开始。它将正式规格和临时媒体分开，并对物理文件计算哈希。从 frontend 运行 `npm run build`，再从 backend 运行 `uv run --locked python -m tests.performance_asset_audit`。需要 PATH 中可用的 ffprobe。更新台账前须重新核实像素、元数据及权利。
2. 看 [灯塔双浏览器](../../../backend/tests/lighthouse_cutscene_browser.py) 的 `scenario` 和 `decorate`。在 backend 运行 `uv run --locked python -m tests.lighthouse_cutscene_browser --storage sqlite`，然后指定本地测试用 `MONGO_URI` 并改为 `--storage mongo`。脚本创建并清理随机专用数据库。在 Windows 可通过 `CHROMIUM_PATH` 选择浏览器。
3. 看[性能采样入口](../../../frontend/e2e/starline_3d.py)和[实际玩家页面采样](../../../backend/tests/browser_media_sample.py)。两个采样分别测 WebGL 绘制和游戏页面 RAF；读数解释及复现命令见性能报告。
4. CI 保留原有验收，并在同一双浏览器矩阵中运行 Mongo 专项，在 SQLite job 执行资产及 PWA 检查。远端结果以本 PR 的 Checks 为准。手机、独显数值和负责人签核保留在 CI 之外。

## R4.1 后续结果

上文 69 行是本次量产前审查当时的台账。T17.3.6.6-R4.1 在不改旧行的前提下追加 4 张 `production_candidate` 场景底图，现行审计为 73 行。画面、来源和未完成项见 [R4.1 报告](../t17-3-6-6-r4-production-assets.md)。这些底图不是已签核的正式素材，T17.3.6.6 仍未放行。
