# T17.3.6.6-R1 · 《末班星轨》1.2.0 完整通关

基线是已合并的 PR #78，`codex/bootstrap@35cf628`。本轮只补星轨 1.2.0 从导轨安装到双人结局的缺口。T17.3.6.6 的正式素材、手机真机、性能预算和三方签核仍然开放，不能把整部作品标成可正式发布。

## 1. 原始问题

1.2.0 的场景和结局文案已经写到 `survey → boarding → decision → completed`，也声明了 `train_dispatched`、`rescue_detour` 和 `return_station`。实际动作在 `install_rail` 结束。安装之后调用 `dispatch_train` 得到 `UNKNOWN_ACTION`，两个结局都不能靠本版操作到达。1.0.0 有接车和投票动作，但不能覆盖 1.2.0 的 S02/S03 证据链。

仓库里没有星轨 1.2.0 的正式发行包或真实用户存档。它仍是内部开发内容，所以动作补在 1.2.0 本身。1.0.0、1.1.0 和灯塔内容没有改。

## 2. 修改方案

沿用 1.0.0 已经在规则引擎里生效的四个动作，写进 1.2.0 内容：

| 动作 | 角色 | 场景 | 成功条件 |
| --- | --- | --- | --- |
| `allocate_power` | B | survey、boarding | 引擎 3、声呐 3、信号灯 1，合计不超过 5。超预算拒绝，不自动关掉别的设备 |
| `confirm_signal` | B | boarding | 信号灯真实供电。确认结果固定为 `blue_double_flash` |
| `set_platform` | A | boarding | 灯号已确认。可选一号、二号、三号轨 |
| `dispatch_train` | B | boarding | 导轨已装、灯号已确认、引擎开、声呐关、灯开，且轨道是 `track_2` |
| `vote_ending` | A 与 B 各自一票 | decision | 只有两票相同才进入 `completed` |

安装后的 S03 不变量改为允许 `boarding`、`decision` 和 `completed`。未安装时仍只能停在 `survey`。错误命令在写入前拒绝，版本和状态不动。

纸面 S05 还要求间隙观察、机械锁和接近许可，并且 `ApproachCompletion` 必须带上这三份证据。本轮没有这些玩家动作，也没有伪造许可。发车只写入世界事实 `train_dispatched`，`s05.dispatched` 保持为空。这是未完成的设计差异，不是已验收的 S05。

前端在导轨安装后改为按场景提示下一步，不再写“本次 S03 试玩到此结束”。能源、轨道和结局选项使用中文名称。拒绝码有对应提示。

## 3. 完整动作链

两位玩家都从新存档开始，先走现有 S02 回声和 S03 双参照，发布并安装 `bridge_2`。之后：

1. B 把能源调成引擎开、声呐关、信号灯开，总消耗 4。
2. B 确认灯号。A 不能确认，灯未供电时 B 也不能确认。
3. A 按自己的站台记录选择轨道。B 不能代选。
4. 错轨时 B 发车被 `WRONG_TRACK` 拒绝。A 改到 `track_2` 后，B 发车，场景进入 `decision`。
5. A、B 分别投票。一票或不一致时留在 `decision`，本人可以改票。
6. 两票一致后 `scene_id=completed`、`completed=true`、`ending_id` 等于该选择。之后命令返回 `SAVE_COMPLETED`。

## 4. 两个结局

真实双 Chrome 上下文、真实 API 和 SQLite 各走一遍：

| 结局 | 路径 | 结果 |
| --- | --- | --- |
| `rescue_detour` | 超预算拒绝、一号轨拒绝、刷新、断线重连、先投不一致再改票 | 双方看到绕行救援，存档版本 31 |
| `return_station` | 正确能源、灯号、二号轨、发车、双方直接投归站 | 双方看到直接归站，存档版本 29 |

公共回顾含“末班列车已完成接车。”和对应结局摘要。完成后行动表消失，再用原会话提交投票得到 HTTP 422 `SAVE_COMPLETED`。

## 5. 存储结果

SQLite：`uv run --locked python -m tests.starline_endings_browser --storage sqlite` 通过。本机 Playwright 浏览器包版本与当前依赖不一致，所以用 `CHROMIUM_PATH` 指向已安装的 Google Chrome。脚本读回临时库，两份存档都是 `completed`，结局 ID 与投票一致，S02 证明和 S03 安装里程碑仍在。公共里程碑包含 `signal_confirmed`、`train_dispatched` 和 `game_completed`。

MongoDB：本机 Docker 数据盘不足，不能启动容器。改用官方 `mongod` 7.0.48，只监听 `127.0.0.1:27017`。`MONGO_URI=mongodb://127.0.0.1:27017/?directConnection=true uv run --locked python -m tests.starline_endings_browser --storage mongo` 通过。脚本创建 `tw_starline_endings_` 加随机后缀的数据库，读回两份 `completed` 存档和对应 `ending_id`、版本与 `script_version=1.2.0`，结束时只删除这个库。复查后该前缀的数据库已经不在。

领域测试 `tests/domain/test_starline_survey.py` 33 项通过，其中两个结局各覆盖错配置、错角色、错轨、单票、不一致、改票和完成后拒绝。星轨领域相关 164 项通过。

Windows 上两条既有 API 重启用例在主动杀掉进程时得到 `httpx.ReadError`（WinError 10054），测试期待的是 `RemoteProtocolError`。失败点在 S03 发布，早于新动作。同组 6 项 SQLite API 用例通过。这是本机连接复位分类差异，不改断言。

## 6. 权限和隐私

A 看不到功率板，也不能分配能源、确认灯号或发车。B 看不到站台检修记录和接车轨道装置，也不能选择轨道。投影测试确认完成后的个人快照不包含对方的这两段原文。灯号颜色在确认后进入公共观察；轨道对照仍留在 A 的私人记录里。

## 7. CI

`.github/workflows/ci.yml` 的现有双浏览器矩阵增加 `tests.starline_endings_browser --storage`，SQLite 与 MongoDB 各跑一次。作业超时从 30 分钟调到 50 分钟，给两条完整通关留时间。远端 Checks 以本 PR 为准，本文件不预写通过。

## 8. 尚未解决

- 纸面 S05 的间隙、机械锁、接近许可和发车竞争矩阵没有实现，`s05.dispatched` 仍为空。
- 正式素材授权、手机真机、性能预算和美术/玩法/QA 签核仍未完成。
- T17.3.6.6 不能标记为全部完成。
