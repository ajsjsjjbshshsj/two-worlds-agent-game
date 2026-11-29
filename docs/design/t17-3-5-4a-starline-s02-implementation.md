# T17.3.5.4a · Starline S02 最小回声轮廓验证

基线为 PR #67 合并后的 `codex/bootstrap@56977d24b3e73ac8cb42253c92a3c1a0042b0a14`。本轮解除 S03 的上游证据缺口，交付独立开发内容 Starline 1.1.0 的 S02。版本内容、身份和存档继续按精确版本绑定。1.0.0 的素材引用、玩法、原存档和两种结局保留。正式发布库未登记 1.1.0。

## 两名玩家的流程

1. A 检查站台检修记录并打开东闸。首次可从本人说明得知，吸声面应朝候车厅。B 检查功率板，打开声呐、关闭引擎，信号灯随预算配置。
2. A 用 `set_echo_baffle({position})` 调整挡片。只有 A、已读记录、在 `survey` 且东闸开启时可调整。收起给出宽散反射，横置的回波不可读，朝候车厅展开才形成可辨识窄峰。
3. B 看见本人声呐读数和可读文字，用 `capture_echo_profile({})` 保存样本。服务器读取当前已确认的前置、能源和挡片，从版本内容选择该配置的九点曲线。内容加载校验每份曲线符合声明，所有位置均有对应曲线，初态不可直接通过，且可形成轨道窄峰的位置恰好有一个。前端只画收到的振幅。
4. 宽散反射和不可读的采样都保留原进度和接受版本，不写入成功回执。A 可调整装置，B 再重试。验证成功后，双方只共享完成状态及公开回顾。正常路径接受 6 条命令，浏览器经过横置再修正的路径接受 7 条。

## 存档与权限

- `EchoProfileEvidence` 属于角色 B，保存版本、采样代次、当时东闸和挡片、声呐/引擎/灯以及九点曲线。ID 由服务器根据 Save、剧本版本、证据类型和接受版本生成。聚合校验拒绝其他档案的证据和伪造 ID。
- `EchoProfileMilestone` 把该证据作为永久完成依据。采样与里程碑共享接受版本，并和 `echo_profile_verified=true`、公共回顾、原 UUID 回执在同一次 Save CAS 更新。重复原请求可读回执；新的采样请求返回已复核。
- 闸位、挡片或能源的实际变化递增 `survey_rev` 并使 S03 的临时样本和资格失效。切回原配置也不会复活旧证据。已验证的 S02 样本仍保留。当实时条件变差时，B 会看到当前轮廓的变化及永久已复核状态。
- A 的个人快照包含挡片、私有提示和授权选项。B 的快照只含本人曲线、说明和采集状态。采样存档字段不作为客户端 DTO。HTTP、WS、读取和命令响应共用角色投影，公开回顾与 NPC 的公开里程碑仅传完成事实。
- 1.1.0 暂停在 `survey`。服务端和行动投影均拒绝旧版一步定位与安装入口。完成 S02 后尚需 S03 取得两份实时测量证据和正式定位。

## 实际验证

| 检查 | 结果 |
| --- | --- |
| `uv run --locked pytest -q tests/domain/test_starline_echo.py tests/api/test_starline_echo.py` | 33 项通过。26 项领域与内容规则，7 项 API。真实 SQLite 与 MongoDB 7.0.48 均覆盖 TCP WS 私密投影、断开后重读、进程重启、成功响应丢失、原 UUID 查询/去重、两个独立连接按两种提交顺序竞争 CAS。 |
| `uv run --locked pytest -q tests/storage/test_repository_contract.py` | 使用 `TWOWORLDS_TEST_BACKEND=sqlite` 与 `mongo` 各执行一次，各 44 项通过。 |
| `uv run --locked python -m tests.starline_echo_browser` | 两个独立 Chromium 会话，A 为 390px 视口、B 为桌面。经浏览器 UI 协作，试错后采集，A 断线期间 B 完成，A 的原连接真实关闭，恢复网络后自动建立新 WebSocket。双方刷新后恢复同一进度。测试使用 SQLite 和临时合成媒体。 |
| 前端 | `npm run typecheck`、`npm run test:unit`（479 项）、`npm run build`、`npm run format:check` 通过。 |
| 后端全量与 CI | `uv run --locked python -m pytest -ra --tb=short`。首次本机运行因临时 MongoDB 退出而中断。重建隔离实例后，全量 **1,954 项通过**。现有 SQLite 浏览器验收作业加入 S02 专项。GitHub CI 的最终结果见 PR。 |
| 静态 | Ruff lint、Ruff format、离线 `uv lock --check`、`git diff --check` 通过。 |

建议依次阅读[内容配置](../../backend/src/twoworlds/content/scripts/starline/1.1.0.json)、[服务端规则](../../backend/src/twoworlds/domain/mechanics/starline_echo.py)、[类型化证据](../../backend/src/twoworlds/domain/puzzles.py)、[角色投影](../../backend/src/twoworlds/domain/projection.py)和[双浏览器脚本](../../backend/tests/starline_echo_browser.py)。复跑浏览器验收前安装前端锁定依赖和 Playwright Chromium，或用 `CHROMIUM_PATH` 指定系统 Chromium。

结构化 S02 动作沿用本页面内的未知结果追踪；重新打开页面可从服务端恢复已经接受的进度，刷新前未确认的本地动作不会自动恢复 UUID。1.1.0 的正式素材及上架另行验收。下一步待审查通过并获得授权后，才开始 S03。S05 仍在后续任务。
