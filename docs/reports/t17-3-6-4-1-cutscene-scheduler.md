# T17.3.6.4.1 · 预渲染演出调度器核心与恢复

本环节从 `codex/bootstrap@25ec780` 实施，基线包含已合并的 PR #74。交付纯 TypeScript 调度器和独立测试。现有游戏操作入口和手动 WebM 样片照常工作。

## 从确认快照到待播队列

`CutsceneScheduler.update(snapshot, sessionGeneration)` 接收 Game Store 当前已接受的个人快照。Store 已负责请求回执、重复提交、WebSocket 恢复和旧响应过滤。调度器读取 Store 本地标记 `from_command`、`from_realtime` 和 `restored`，结合上一份简化基线判断这次变化是否连续。它不读取命令参数、按钮事件、中文提示、完整世界状态或伙伴投影。

一个候选需要同时满足三项条件。

1. 同一会话、存档、房间、剧本、内容版本和角色内恰好增加一版，来自即时命令确认或实时更新，且没有恢复标记。
2. 声明匹配实际角色、精确的剧本版本和当前目标场景，并匹配该版 `public.recap.milestones` 的 `kind` 与 `subject_id`。
3. 当前个人投影 `presentation.cues` 含有声明的 cue。cue 存在只证明当前授权，仍需通过前两项才能入队。

例如，A 从第 22 版看到第 23 版的 `rail_installed`，若已接入 A 在 `boarding` 的授权演出声明，调度器将该 cue 入队。B 通过已有连接收到连续第 23 版时，独立按 B 的声明和个人投影判断。A 若丢响应并使用原 UUID 拿到重复回执，Store 将新状态作为恢复，调度器直接更新基线。这个例子使用现有公共里程碑，测试中的 cue 名称为夹具。

| 输入 | 调度结果 |
| --- | --- |
| 首次加载、刷新或切换存档、账号、角色、剧本版本 | 取消旧播放与队列，记录新基线 |
| 恢复快照、普通 HTTP 读档或跨版跳跃 | 清理旧工作，更新基线 |
| 相同版本或较旧版本 | 不入队，较旧快照不替换基线 |
| 连续新版本进入另一场景 | 取消旧场景工作，再检查目标场景当前版的授权 cue |
| 同场景的授权撤销 | 移除失去授权的等待项，停止失去授权的当前播放 |

## 去重、顺序和中断

内存键由存档 ID、剧本 ID、剧本版本、角色、接受版本和 cue ID 组成，入队时即登记。一个实例返回之前的存档时仍记得已消费键。队列先按接受版本，再按 cue ID 字符顺序排列，不受 API 数组顺序和设备语言影响。调度器只保留这类键及任务身份，不保存快照、字幕、视频进度或资源地址。

`startNext()` 最多发出一个播放句柄，携带不可变任务和 `AbortSignal`。`finish(handle, outcome)` 接受当前句柄的完成、跳过或失败，之后可取下一项。取消先释放当前句柄再触发 abort。即使播放器在中断后返回，也无法覆盖新场景的播放结果。检测到跳版、换场或授权失效时，旧队列及时清理。播放结束不提交游戏命令。

`setBlocked()` 可独立处理后台、断线和减少动态效果。开启任一阻塞时立即取消现有任务。全部解除后，先观察一次当前权威快照建立基线，同版本快照可以完成这一步。这样即使中断期间从未收到快照，也不会把恢复后首帧当作新剧情。`dispose()` 用于离页，释放状态并拒绝迟到输入。减少动态效果时原有画面和文字仍由现有 UI 提供。

## 阅读和验证

1. [scheduler.ts](../../frontend/src/3d/cutscenes/scheduler.ts) 的 `CutsceneDeclaration` 定义匹配数据，`update` 核对快照与授权，`startNext`、`finish`、`setBlocked` 和 `dispose` 控制播放生命周期。
2. [cutscene-scheduler.spec.ts](../../frontend/tests/cutscene-scheduler.spec.ts) 使用真实调度器和解析过的个人投影，覆盖来源、连续版本、顺序、重复回执、授权撤销、恢复、切档及迟到回调。
3. 在 `frontend` 运行 `npm run test:unit -- tests/cutscene-scheduler.spec.ts` 重现专项；`npm run test:unit`、`npm run typecheck`、`npm run build`、`npm run format:check` 为完整前端回归。当前环节通过单测观察调度，不声明已经有正式演出入口。

本机专项 25 项通过。前端完整回归共 32 个文件、555 项通过，类型检查、Vite 生产构建及 Prettier 格式检查均通过。生产构建验证现有运行入口，真实播放器联动由下一环节单独验收。

## 后续边界

当前投影提供结构化公共里程碑与角色授权 cue，足以实现公共事件的角色限定镜头。客户端尚无通用的角色私有演出事件、受保护视频类型或视频字幕时间轴。本轮没有声明实际视频映射，也没有添加服务器字段。T17.3.6.4.2 可接入 Vue 播放器、Game Store 订阅、页面生命周期、跳过、静帧和字幕替代，再做真实浏览器验收。涉及私有事件或私有视频的协议与授权需按实际内容单独核对。

## R1 · 正常结束、实时回执竞争及 CI 调查

### AbortSignal 生命周期

| 结果 | 信号 | 队列行为 |
| --- | --- | --- |
| `completed` | 保持未中止 | 结束当前项，下一项可以启动 |
| `skipped` | 中止 | 清理当前播放，下一项可以启动 |
| `failed` | 中止 | 终止当前项尚未完成的异步工作，下一项可以启动 |
| `cancelled` | 中止 | 换档、换场、后台或离页清理旧作用域的工作 |

`endCurrent` 先使播放句柄失效并记录结果，再按结果决定是否中止。中止监听器即使同步提交旧结果也会被拒绝。正常结束由播放器执行自然结束清理。场景或页面切换后，旧结果也随作用域清理。回归先在 `0ad3566` 复现正常完成后 `signal.aborted === true`，加上条件中止后通过。

### WebSocket 先到

Store 与调度器联合测试使用实际投影结构。以第 22 版为基线，先从 WebSocket 接收含 `rail_installed` 公共里程碑的连续第 23 版。A 的晚到首次成功回执或 `duplicate=true` 回执只确认原操作。同版 HTTP 读档和恢复快照也无法再次入队。B 使用独立的角色投影，验证仅匹配 B 的 cue，投影不含 A 的导轨音频。测试沿用 Starline 1.2.0 声明的 cue，未扩展事件协议。现有 Store 可表达已确认来源，WebSocket 快照没有单次命令发起者身份，调度器据此按个人授权处理。

### 原 CI 失败与对照

[原失败任务](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46574388855/job/142393121763) 的原 2D 星轨步骤通过，实时 3D 步骤在 `cue(page, "survey-verified")` 等待 30 秒后超时。到达该行前，脚本已经检查两端到达第 14 版且画面阶段为 `verified`。原日志没有记录失败角色、两端演出次数、首个接受快照的来源或浏览器错误，因此无法从该次运行确认缺失演出标记的具体原因。现有 HTTP 补读先于 WebSocket 时会以恢复模式应用同版快照，且后台和低画质静态档可以抑制演出。两者都是候选路径，日志不足以判定是哪条。

基线与原 PR 的浏览器脚本 Git blob 同为 `2ff1b485f64f2abed5fa1e9ed832859532e8ff8f`。Game View、StationPreview、既有实时 3D、Store、同步服务和 CI 配置差异为空，新增预渲染调度器当前未被运行入口导入。[合并基线 CI](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46572521048) 的同一步骤通过。现有证据将失败定位到既有实时 3D 验收路径，未显示预渲染调度器回归，历史失败的精确成因仍未验证。

本机对照使用 Windows Chrome 158.0.8127.38、真实 SQLite 和两个浏览器上下文。干净独立基线工作树 `25ec780` 与 PR 修订均从 `backend` 执行 `uv run --locked python -m tests.starline_survey_browser --3d`。命令和断言保持原样。

| 验证 | 实测结果 |
| --- | --- |
| 干净基线 `25ec780` | 1/1 通过。两端完成 S03 复核、恢复到第 23 版，安装演出计数 A/B 为 `[1, 1]` |
| PR #75 R1 修复 | 连续 2/2 通过。两轮均通过 `survey-verified`，两端最终第 23 版，安装演出均为 `[1, 1]` |
| `npm run test:unit -- tests/cutscene-scheduler.spec.ts tests/game-websocket.spec.ts` | 69 项通过，其中调度器 26 项 |
| `npm run test:unit` | 32 个文件、559 项通过 |
| `npm run typecheck`、`npm run build`、`npm run format:check` | 均通过 |
| `git diff --check` | 通过 |

### Ubuntu CI 复跑

| 提交与运行 | SQLite 实时 3D 结果 |
| --- | --- |
| `25ec780` [基线第 2 次](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46572521048/job/142461649017) | 同一步骤通过 |
| `876cbe5` [R1 第 1 次](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46593939241/job/142458295833) | 通过第 14 版 `survey-verified`。两端已读到第 16 版后，B 侧 `sonar` 录得次数未达 3 次，脚本第 256 行断言失败。该次 CI 14/15 通过 |
| `876cbe5` [R1 第 2 次](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46593939241/job/142462903595) | 同一步骤通过，整轮 CI 15/15 通过 |

第二次失败与原先的等待超时发生在不同断言。日志能确定权威进度已更新，但未记录具体演出次数、页面可见性、画质档、浏览器异常或首个快照的来源，无法确认每次缺失的原因。旧实时 3D 路径和验收脚本在对照分支一致，预渲染调度器尚未接入页面。保留原浏览器断言和等待预算，Ubuntu 实时 3D 验收的稳定性仍需观察。

## R2 · SQLite Local Demo 断网验收

[原始失败](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46596336660/job/142466273892) 来自 `starline_local_demo.py:85`。普通 S03 流程在 `starline_survey_browser.py:305` 调用 `disconnect()`，`lighthouse_signal_browser.py:146` 的旧 WebSocket 关闭断言失败。当时 A 已被置为离线，流程尚未执行发布、安装和后端重启。原日志只有组合断言结果，无法区分浏览器仍持有旧连接与 Playwright 未收到关闭报告。

普通流程用 `expect_websocket` 捕获连接，然后模拟离线并等待 Playwright 的 `close` 和 `is_closed()`。实时 3D 流程另外等到浏览器报告离线，再显式派发页面 `offline`，通过浏览器对象的 `readyState` 检查关闭，并核对新旧连接。应用收到 `offline` 会取消重试和读档、关闭旧 WebSocket 并隔离尾随回调。服务端收到 ASGI `websocket.disconnect` 后退出连接所属的订阅循环。前后端这一运行链路、两个浏览器脚本、Compose 和 CI 配置在基线与待审提交相同。

本机用真实 SQLite、Chrome 158 和两个独立浏览器上下文做四次事件探针。四次都收到原生 `offline`，A 的连接均进入 `CLOSED`，B 保持 `OPEN`，A 复网后建立新连接。两次预先等到 `OPEN` 的尝试观察到应用以该状态调用 `close()`。另两次在连接建立期间先观察到 Playwright 的 `socketerror` 且 `is_closed() == False`，随后才收到 `close` 且 `is_closed() == True`。探针未复现超时或长期存活的旧连接。Playwright 的 `is_closed()` 与 `close` 共用其关闭通知，不能独立证明服务端连接状态。

| 验证 | 实际结果 |
| --- | --- |
| 干净基线 `25ec780` 的 Ubuntu Compose | [原样复跑](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46572521048/job/142475587141) 通过，沿用真实 SQLite、Chromium 和原断言 |
| 待审提交 `852f9a1` 的 Ubuntu Compose | [原样复跑](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46596336660/job/142475564942) 通过。该 SHA 首次失败，复跑完成断网、重连、v23 持久化和后端重启，整轮 CI 15/15 通过 |
| 两个提交本机 `uv run --locked python -m tests.starline_local_demo --compose` | Docker Linux daemon 的命名管道不可用，两个入口都在等待本地 Demo 就绪时退出。Compose 证据来自 Ubuntu CI |
| 本机 `uv run --locked python -m tests.starline_local_demo` | Windows 原生 Demo 通过，完成注册、同房、S02/S03 和 v23 后端重启恢复 |
| 本机 `tests.starline_survey_browser` 与 `--3d` | 两项均通过。3D 最终双方均恢复到 v23，安装演出计数为 [1, 1] |
| 本机前端与 Ruff | 559 项单测通过。TypeScript、生产构建、Ruff lint 和 format 通过 |
| Ubuntu 后端与 loopback | 全量 pytest 1999 项通过。真实 SQLite 与 MongoDB loopback 2 项通过。本机全量受临时目录权限和数据库环境限制，loopback 另遇 SQLite HTTP 连接超时与缺少 Mongo 配置 |

后续纯文档提交 `47e2a95` 的 [Ubuntu CI](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46600234504/job/142479348173) 在更早的 `starline_echo_browser.py:54` 再次命中同一关闭断言，Compose 未执行。针对共享辅助函数做两次控制实验，先等真实 WebSocket 打开，再拦截原生页面离线事件。两次均出现 `navigator.onLine == false`、浏览器连接仍为 `OPEN`、原断言超时。显式送达离线事件后，两次均观察到 A 的真实关闭、B 保持连接及 A 复网新建连接。该实验验证了网络模拟与应用离线通知缺失时的故障机制。原 CI 没有记录通知或连接状态，当次具体触发过程仍未确认。

`lighthouse_signal_browser.py` 的共享 `disconnect()` 现在沿用实时 3D 的事件顺序。先确认真实网络模拟已将浏览器置为离线，再向应用派发 `offline`。真实 Playwright `close` 和 `is_closed()` 两项检查，以及 8 秒等待预算全部保留。修改后同一控制实验通过 2/2，本机 Starline S02 和 S03 普通双浏览器脚本均通过。生产同步、服务器、两个角色和后续重连的行为保持原实现。建议先读 `disconnect()`，再看 `save-recovery.ts` 的 `suspend()` 及 WebSocket 路由中的 `receive_text()`。R2 停在 PR 审查。
