# T17.3.5.4b · Starline S03 双参照定位与测量批次

基线为 PR #68 合并后的 `codex/bootstrap@0846969784b5a664210cbbd15cfa10803638dd51`。Starline 1.2.0 是独立开发内容，继承 S02、原场景、角色、两种结局定义和媒体引用。正式发布库未登记 1.2.0，旧的 1.0.0 与 1.1.0 内容文件未变更。

## 玩法和状态

1. A/B 分别读站台记录和功率板，设置东闸、正确挡片和勘测能源，完成 S02 回声复核。S03 要同时看到已持久化的 S02 证据和当前可辨识的轨道窄峰。条件变差后恢复设备即可重开。
2. A 从本人的维修图选站台参照。B 可以先开批并取近端读数，A 随后首次标记时保留同一批近测。换标或用 `null` 撤标时进入新代次，旧引用退出当前证据。
3. B 在当前批内先取近测、再按 A 当时的引用取远测。近端反光不能接受。远端边缘无交集，横梁标钉可能给出多个共同候选，旧巡检标钉可能给出唯一但错误的轨段。试错可换标、换批和重采，旧证据只保留失效摘要。
4. B 复核两份候选，交集唯一且符合内容定义的真实断点时签发定位验证。B 随后发布施工位置。A 从公开位置安装导轨，进入 `boarding` 并锁闸。正常路径从新档接受 13 条命令。1.2.0 的可玩流程到安装结束。

| 服务端阶段 | 当前可执行的关键操作 |
| --- | --- |
| `no_batch` | S02 完成且当前条件合法时，A 可标记、B 可开批 |
| `collecting` | 当前批内依序取近测与远测，A 可补上仍缺的参照 |
| `ready_to_verify` | 双样本和参照齐备，B 可复核或重开批 |
| `verified` | B 可发布，配置变化仍会撤销临时资格 |
| `published` | 双方收到施工位置，A 可安装，工位已永久锁定 |
| `installed` | 安装里程碑保存，场景为 `boarding` |

## 证据、参数与角色边界

- 复用 `SurveyBatch`、`TrackReference`、`NearSample`、`FarSample`、`TrackVerification` 和 `TrackPublication`。ID 由 `EvidenceContext` 绑定保存档与脚本版本。存档只接受正确类型、创建角色、父级关系、接受版本和代次一致的当前引用。
- 真实闸位、挡片或能源变化推进 `survey_rev`，失效临时证据。切回原设置也要重采。S02 的永久证据和已经发布的工位继续保留。发布提交在同一次 Save CAS 中保存持久工程证据、世界事实、事件、公共回顾与 UUID 回执，安装另行提交自己的里程碑。
- A 只收本人维修图、标记详情、进度与已发布施工位置。B 只收自己当前样本与候选、取景操作、授权的参照 ID 和发布后的施工位置。私有图、原始标钉、对端候选和内部证明不会进入公共回顾或 NPC 的共享上下文。
- 请求采用明确的 JSON `null`，用于首次开批与撤标。动作参数 Schema 与前端校验支持声明 nullable，原有装置值、事实、动作缺省参数约定沿用。发布命令使用 `scan_track({verification_id})`。旧版命令分别按各自存档绑定的版本处理。

## 代码阅读顺序

1. [Starline 1.2.0 内容](../../backend/src/twoworlds/content/scripts/starline/1.2.0.json)里查标钉和取景，再读[加载校验](../../backend/src/twoworlds/content/schema.py)。
2. 在[领域规则](../../backend/src/twoworlds/domain/mechanics/starline_survey.py)沿 `apply` → `_sample` → `_verify` 读到发布、安装和校验。对照[证据模型](../../backend/src/twoworlds/domain/puzzles.py)和[角色投影](../../backend/src/twoworlds/domain/projection.py)。
3. 看[双角色面板](../../frontend/src/components/game/StarlineSurveyPanel.vue)及[双库 API 测试](../../backend/tests/api/test_starline_survey.py)，再复跑[双浏览器脚本](../../backend/tests/starline_survey_browser.py)。

## 验证

| 检查 | 命令与结果 |
| --- | --- |
| S03 领域与 API 专项 | `uv run --locked pytest -q tests/domain/test_starline_survey.py tests/api/test_starline_survey.py`。**42 项通过**（31 项领域、11 项 API）。覆盖双角色投影、真实 SQLite 与 MongoDB 的进程重启、发布响应丢失、原 UUID 回执、改标与远测竞争、改配置与发布竞争。 |
| 后端全量 | `uv run --locked python -m pytest -ra --tb=short`。最终统计在 PR。 |
| 仓储契约 | `uv run --locked pytest -q tests/storage/test_repository_contract.py`，分别指定 SQLite 和真实 MongoDB，各 44 项通过。 |
| 双 Chromium | 安装前端锁定依赖后，在 `backend/` 执行 `uv run --locked python -m tests.starline_survey_browser`。本机可用 `CHROMIUM_PATH` 指定 Chromium。本机通过。A 使用 390px 视口，B 使用桌面视口。实测错测、无交集、换批、配置往返、断线时发布、WebSocket 自动重连及刷新后读到安装里程碑，共 23 条接受命令。使用 SQLite 与临时测试发布包，已纳入现有 CI 的 SQLite 角色验收作业。首轮 CI 的既有 S02 脚本把断网时先到的 socketerror 当作等待失败。S02/S03 改用共用关闭事件监听，保留真实关闭和重新连接断言，两段本机重跑通过。 |
| 前端和静态 | `npm run typecheck`、`npm run test:unit`、`npm run build`、`npm run format:check`，及 Ruff lint/format、离线锁检查和 `git diff --check` 通过。Vitest 共 483 项。 |

1.2.0 尚待正式素材与发布审核。结构化命令的未确认 UUID 仍只保留在发起页面，已提交进度可刷新恢复。S05 对位机械锁、接近许可与发车留待独立任务。
