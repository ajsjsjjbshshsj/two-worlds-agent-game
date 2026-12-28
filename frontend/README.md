# TwoWorlds 前端

## T13.2 · PWA 与安全离线

生产构建生成 manifest、原创安装图标和原生 Service Worker。按下文配置好公开 API 地址后执行 `npm run build`，再用 `npm run preview -- --port 4173 --strictPort` 验证；后端允许来源需对应实际 preview 地址。开发模式不注册 SW。HTTPS 或受浏览器认可的 localhost 才具备安装条件。

只在浏览器提供真实安装事件时显示安装按钮；Chrome/Edge 可使用浏览器安装菜单，iPhone/iPad 在 Safari 分享菜单添加到主屏幕。不同浏览器流程不同，真机和操作系统原生安装仍未验证。

只缓存 10 个公开构建资源，不缓存首页网络响应、任何 API、Cookie、私人存档、私聊或受保护媒体。断网重开仅显示公共离线说明，点击重新连接后验证会话；从原书架继续时读取权威存档并核对原 UUID，不自动重发命令。更新等待旧窗口退出，不强制刷新当前游戏。详情、复验命令与真实 SQLite 证据见 [T13.2 报告](../docs/reports/t13-2-safe-pwa.md)。

以下各日期段落中的功能限制按当时阶段保留，当前状态以开发交接与最新报告为准。

T06.3.3 接入邮箱注册、登录与密码找回。房间、书架、游戏与受保护媒体使用相同的 HttpOnly 会话。T10.1 与 T10.2 报告中的匿名账号、恢复密钥与提醒是历史设计，现行流程见 [T06.3.3 报告](../docs/reports/t06-3-3-frontend-email-auth.md)。

## 本地运行

使用 `package.json` 支持的 Node 版本。先按 [后端开发说明](../backend/README.md#17-开发专用http启动器t102)启动显式 SQLite 或 MongoDB 后端，独立本地验证可用 `TWOWORLDS_EMAIL_MODE=console` 从后端开发控制台查看验证码。

在 `frontend` 目录：

```bash
npm ci
VITE_API_BASE_URL=http://127.0.0.1:8016 npm run dev -- --port 5186 --strictPort
```

在 PowerShell 中先执行 `$env:VITE_API_BASE_URL='http://127.0.0.1:8016'`，再运行 `npm.cmd run dev -- --port 5186 --strictPort`。浏览器打开 `http://127.0.0.1:5186`。后端 `TWOWORLDS_ALLOWED_ORIGINS` 须精确包含该来源。前后端端口可不同，本地联调用同一主机名与协议，避免将 `localhost` 与 `127.0.0.1` 混用。Vite 环境变量是公开配置。

### R4.2 · Windows 本地双人试玩

以下两个终端都从仓库根目录开始。所有服务仅监听本机回环地址，试玩使用独立 SQLite 文件、控制台验证码、AI demo 模式和测试专用内容目录。生成器提供两部剧本各 `1.0.0` 和 `1.2.0`，输出标记为 `LOCAL DEMO ONLY - SYNTHETIC TEST-ONLY - NOT FORMAL PUBLICATION`。R4.2 的四段无声候选视频由 Vite 开发开关启用。

终端一运行后端。每次照抄下面命令会创建新目录；若要继续之前的试玩，把 `$demo` 指向旧试玩目录并跳过生成命令。试玩存档保存在该目录下的 `demo.sqlite`。

```powershell
uv sync --project backend --locked --group dev
$demo = Join-Path (Get-Location).Path ('work/r42-local-' + [guid]::NewGuid().ToString('N'))
uv run --project backend --locked python -m twoworlds.demo_content (Join-Path $demo 'bundle')
if ($LASTEXITCODE -ne 0) { throw 'Demo content generation failed' }

$env:TWOWORLDS_MODE = 'demo'
$env:TWOWORLDS_STORAGE_BACKEND = 'sqlite'
$env:TWOWORLDS_HOST = '127.0.0.1'
$env:TWOWORLDS_PORT = '8016'
$env:TWOWORLDS_SQLITE_PATH = Join-Path $demo 'demo.sqlite'
$env:TWOWORLDS_DEMO_PUBLICATION_ROOT = Join-Path $demo 'bundle/releases'
$env:TWOWORLDS_ALLOWED_ORIGINS = 'http://127.0.0.1:5186'
$env:TWOWORLDS_EMAIL_MODE = 'console'
$env:TWOWORLDS_AI_MODE = 'demo'
$env:TWOWORLDS_SHOW_UNRELEASED = 'true'
$secret = [byte[]]::new(32)
$generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$generator.GetBytes($secret)
$generator.Dispose()
$env:TWOWORLDS_VERIFICATION_SECRET = [Convert]::ToBase64String($secret)
uv run --project backend --locked python -m twoworlds.server
```

终端二运行前端。保持前后端都使用 `127.0.0.1`，这样两个端口间可共享当前浏览器的本地会话。

```powershell
Set-Location frontend
npm.cmd ci
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8016'
$env:VITE_DEMO_MODE = 'true'
$env:VITE_CINEMATIC_CANDIDATES = '1'
npm.cmd run dev -- --port 5186 --strictPort
```

1. 用两个独立浏览器配置打开 [试玩首页](http://127.0.0.1:5186/)，例如 Chrome 普通窗口和 Edge 普通窗口。每边点「立即注册」，分别使用 `r42-a@example.test` 和 `r42-b@example.test` 或两组新地址，并设置各自密码。点击发送验证码，去后端终端复制对应邮箱 `purpose=register` 后的六位 `code`，再点「注册并登录」。
2. A 创建双人房间并复制邀请链接。B 在自己的浏览器打开整条链接，点「进入我的房间」，再确认加入。双方看到「双方已就位」后，A 先进入书架，选择剧本的 `1.2.0` 并开档。B 再进入书架点击继续。若 B 已提前打开书架，刷新后再继续。两部剧本可使用同一房间，从游戏页点「返回书架」切换。
3. 玩家动作需由服务器确认。希望看动态视频时，确认浏览器或系统没有为该页启用「减少动态效果」。该设置开启时显示静态替代。请在触发前让两个浏览器窗口可见，以免后台场景暂停。已确认的旧情节在刷新或返回时不会重播，重看可新开房间从头走一遍。

| 候选镜头 | 触发动作 |
| --- | --- |
| `rail_join` · 导轨接通 | 星轨 1.2.0。双方检查各自线索，A 将回声闸开向东、挡板朝候车厅展开并设置主桥标钉，B 开声呐并采集回声轮廓。B 开启测量批次，采集近端锚点、桥侧锚点，复核并发布施工位置。A 点击「安装已发布导轨」。 |
| `homecoming` · 直接归站 | 星轨 1.2.0。安装后 B 设置引擎开启、声呐关闭、灯开启，确认站台信号。A 依次核对站台信号、选二号轨、查看间隙并锁定对位，B 确认接近许可并发车。双方选择「直接归站」。 |
| `signal_lock` · 信号锁定 | 灯塔 1.2.0。双方检查各自设备线索，B 选琥珀滤镜。A 将 90° 的稳光切到脉冲并标记变化。B 确认光束对照并发出挑战，A 根据自己的维护带提交回信。B 核验后点击「锁定信号」。 |
| `guide_ship` · 立即引航 | 灯塔 1.2.0。锁定后 B 给塔供电，A 检查时钟，B 选择稳流，A 复位到静止刻线并维修。A 读完整潮刻册并提交潮汐范围，B 沿岸细扫、定向复扫再确认航路。双方选择「立即引航」。 |

游戏页顶部的「询问潮汐记录员」面板可以发送私密问题。Demo 模式会标注固定回复。「查看场景提示」和「查看下一条提示」依次展开当前场景的提示。要在 A、B 两边观看动态镜头，两边的「减少动态效果」都应处于关闭状态。

关闭时在两个终端分别按 `Ctrl+C`。保留试玩目录即可下次继续。更新代码后可在同一目录重启后端，继续使用原有试玩账号和存档。目录接口可直接访问 [`127.0.0.1:8016/api/scripts`](http://127.0.0.1:8016/api/scripts)。要用隔离临时库复验完整轨迹，在 `backend` 运行 `uv run --locked python -m tests.starline_local_demo --cinematics`，需要预先安装 Playwright Chromium。

## 页面与会话

| 路由 | 行为 |
| --- | --- |
| / | 邮箱登录、验证码注册、密码找回、当前账号和登出 |
| /pairs | 查看自己的房间、创建房间或确认加入 |
| /pairs/:pairId | 查看成员和角色，未满员的 A 生成或刷新邀请 |
| /pairs/:pairId/library | 列出已发布剧本和本人存档，按绑定版本开始或继续 |
| /saves/:saveId | 展示个人快照和可用操作，按授权读取图片、音频和字幕 |

首次加载、页面重新聚焦或从后台恢复时，通过 `GET /api/me` 确认 Cookie 会话。接口 401 表示会话无效，保护页面返回登录并清理私人数据。身份验证遇到网络异常或 503 时显示重试入口，恢复确认前暂停私人内容及写入。注册或登录结果未知时用 `GET /api/me` 确认，密码不会自动重发。登出超时会明确提示撤销尚未确认。

账号变化、确认为登出、会话失效或密码重置会推进会话代次。房间、书架和游戏利用代次丢弃迟到结果，场景与音频停止旧加载并释放对象 URL。邀请只经 URL Fragment 传递，读取后即从地址栏清除，保留到明确确认加入或离开当前会话。

HTTP 和媒体均使用 `credentials: 'include'`、`cache: 'no-store'`、`redirect: 'error'`。浏览器自动附上 HttpOnly Cookie。T06.3.4 将清理接入前端启动，只移除当前来源的 `sessionStorage` 旧会话键和旧提醒键，以及 `localStorage` 中旧版按账号保存的恢复提醒键。应用仅检查键名。同源其他标签页各自在重载时清理自己的 `sessionStorage`。当前会话同步标记及其他键保留，存储权限拒绝时仍可走 Cookie 认证。

**正式目录当前为空。** 非空书架依靠已发布内容。重做本地演示时，为 `TWOWORLDS_SQLITE_PATH` 配置一个新的独立文件路径，或为专用 Mongo 实例配置一个新的空 `MONGO_DATABASE`。在新库重新注册即可保留原有演示数据。隔离验证与正式发布边界见 [T06.3.4 报告](../docs/reports/t06-3-4-identity-cleanup-acceptance.md)。

```bash
npm run typecheck
npm run test:unit
npm run build
npm run format:check
```

## T11.2 · 基础音频与字幕

游戏页在场景下方新增声音与字幕区域。首次打开不播放；点击“启用声音”启动当前环境音。可分别调整环境音/设备音效/旁白音量，全局静音或关闭声音，旁白可暂停、继续、跳过与主动重播。字幕独立开关和字号，静音/音频不可用仍可阅读当前角色授权内容。进入后台停止声音；回来需主动开启。现有本地启动命令与API地址不变。

读取顺序：`types/audio.ts` → `services/audio-assets.ts` → `services/media.ts` → `services/audio.ts` → `stores/audio.ts` → `components/game/AudioControls.vue`、`AudioSettings.vue`、`SubtitleDisplay.vue` → `views/Game.vue`。后端现有音频MIME白名单、32MiB上限与角色权限不变。首次快照基线不重播历史；只有后续确认快照中的新Cue触发一次性声音。手动刷新获取搭档进度，尚无WS实时同步。

正式发布目录仍空，不会出现可供正式游玩的音频内容。测试的合成WAV与临时发布库严格隔离，不能作为正式配音。现有内容只提供整段中文transcript/alt_text，没有说话人或逐句时间戳；默认speaker=null、start_time=0、duration=null。资源失败不阻断行动，授权文字保留。没有新增依赖、ESLint或大型音频框架。实际检查结果、已知后端基线失败、Chrome与真机验证界限见[报告](../docs/reports/t11-2-audio-subtitles.md)。

PR #27审查修复：`presentation.operation_sfx`由服务端标记当前授权的设备操作声音，发现线索仅开放资源和文字；只有新命令成功CAS提交的`audio_events`触发对应声音。客户端验证其接受版本与Cue权限，使用接受版本+cue_id+asset_id去重，连续实际操作可再次发声，同请求重试不重放。`gameApi.read`不恢复历史事件，丢响应再确认不补播；没有可靠事件日志或伙伴操作音效追溯。阅读新增`backend/domain/audio.py`与`application/audio.py`，再读`services/game.ts`、`types/game.ts`和`audio-assets.ts`。详见[T11.2审查修复报告](../docs/reports/t11-2-audio-subtitles.md#pr-27-审查修复2026-11-17)。

## T11.3.1 · 两个确认状态驱动的因果演出原型

场景现在可在相邻确认版本发生授权false→true时播放短反馈：灯塔A时钟箱通电、星轨B声呐就绪。初次读档/刷新只显示最终状态，同版本不重播，跳过多个操作时不补演。后台、切档/角色/凭证、离页或减少动态会取消旧轨道；没有动画支持也能继续看正确状态并操作。声音开关不控制动画，演出不生成任何操作音效，T11.2的audio_events保持原样。

阅读顺序：`services/causal-performance.ts` → `performance-animation.ts` → `SceneRenderer.vue` → `LighthouseScene.vue`/`StarlineScene.vue` → 新增两个performance测试文件。运行`npm run test:unit -- tests/causal-performance.spec.ts tests/performance-scene.spec.ts`学习机制；前端全量251通过，typecheck/build/format通过。[详细报告](../docs/reports/t11-3-1-causal-performance.md)含真实双角色检查和临时TEST-ONLY演示库的观察步骤。正式目录仍空，未发布正式素材，未宣称Safari/iOS/Android真机通过；本轮只完成T11.3.1。

## T11.3.2 · 合作节点与可跳过结局原型

复用CausalPerformance与原WAAPI播放器：灯塔包含光束聚焦、供电、维修/航道就绪；星轨包含声呐就绪、扫描定位、导轨连接，各3处物理合作反馈。两套关键演出只从相邻确认的decision→completed启动，按当前公开结局显示引航/待潮或救援/归站。右下角“跳过演出”支持键盘和触屏，仅取消视觉，不发命令、不改存档/版本，也不停止或重写原旁白字幕。首读、同版本、跳版本或减少动态只保留正确最终状态，仍需手动获取搭档进度。

该阶段原251项保留，新增77，历史全量328通过；typecheck/build/format通过。`npm run test:unit -- tests/cooperative-performance.spec.ts tests/cooperative-scene.spec.ts`可学习新增机制。先读causal-performance.ts的字段与显式转场，再读performance-animation.ts、SceneRenderer的skip和两个SVG的最终状态。[详细报告](../docs/reports/t11-3-2-cooperative-performances.md)含真实SQLite/TCP四结局双角色检查、临时测试库观察方式和限制。正式素材未发布，真机未验收，本轮不表示QA-M01～M07全部完成。
