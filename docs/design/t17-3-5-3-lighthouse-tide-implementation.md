# T17.3.5.3 · 灯塔时钟与潮汐证据实现

基线 `b6ff7f41feb1a9d4f4f3c81b7c7952b8706cf4c0` 包含 PR #65。仓库正式发布库仅有空注册表，未见 1.1.0 发布包。采用独立开发版本 1.2.0，显式启用 L03 和 `lighthouse_tide`，方便保留 1.1.0 的行为和重现旧验收。测试只封装合成媒体，不调用正式发布流程。

## L04 · 双人校准

- B 用既有 `route_power({target})` 给塔供电，再用 `stabilize_supply({mode})` 选择 `direct` 直送或 `steady` 稳流。塔供电时仪表分别显示波动或稳定，A 只见钟箱通断和本人指针是否稳定。
- A 在有电时用既有 `inspect({target:"clock_gears"})` 打开机械记录。擦痕是急停留下的旧位置，静止刻线是复位参照。A 用 `align_clock_index({position})` 选择 `scratch` 擦痕或 `rest` 静止刻线。擦痕校准拒绝且不写入，缺塔供电、齿轮发现或稳流时不能校准。
- 首次正确校准保存 B 的稳流接受版本和 A 的校准接受版本，同次写 `clock_calibrated`。实时维修资格由永久校准、当前塔供电、稳流和既有检修条件共同决定。断电暂停资格，原稳定档位和校准保留。恢复同一供电条件即可继续，无需重复复位。拨到直送后需返回稳流才能修钟。
- 时钟通过既有 `repair_clock({mode:"steady"})` 修复。修复、能源去向和供电档位的真实变化推进 `tide_config_rev`，每个命令至多一次。同值与拒绝操作无影响。

## L05 · 测量与恢复

| 派生阶段 | 条件 |
| --- | --- |
| WAIT_REPAIR | 尚未修钟 |
| WAIT_POWER | 已修钟、塔无电。A 仍可读及提交档案 |
| COLLECTING | 已修钟、塔有电，尚缺 A 范围或 B 初扫 |
| READY_FOR_RESCAN | 当前范围与初扫已齐 |
| VERIFIED | 已取得同代复扫及验证 |
| CONFIRMED | 已消费证据并确认航路 |

- A `inspect_tide_record({record_key})` 从授权只读资料生成阅读证据。正式潮刻支持早、中，局部观测卡只覆盖早段。A 用 `submit_tide_range({reading_id})` 提交当前阅读。重新打开别的记录保留已提交阅读与范围，正式换范围才撤销复扫与验证，保留 B 的有效初扫。
- B `scan_tide_sweep({mode})` 可用粗测 `quick`（早、中、晚）、外缘 `outer`（晚）、沿岸 `coastal`（中、晚）。三个模式分别依据覆盖范围、逆浪和边缘地形的确定性读数。结果归 B。重扫替换初扫及下游证据。
- B `verify_tide_sweep({range_id,scan_id})` 引用 A、B 当前活跃证据，服务器计算交集。空值和多值分别提示换区域和细扫。单值在独立定向复扫中仍须通过三段连续性判定。稳流下三段均通才能签发；直送的负载波动会中断连续观测，修钟后仍可通过切回稳流重测。用局部卡或低分辨率扫描得到的唯一候选同样必须经过复扫。
- 成功以不同的服务端 ID 同次写入复扫和验证。B 用 `confirm_route({verification_id})` 重新核验范围、初扫、复扫、验证、配置与供电，再在一次 CAS 中消费证据、写入 `TideCompletion`、航路里程碑、剧情事件、决策场景与回执。中段是验证窗口，原有两种结局由 `vote_ending` 决定。
- 断电、回电或变更档位时，A 的静态阅读与提交、时钟修复和首次校准保留。旧初扫、复扫、资格进入失效历史。恢复原配置也须重新测量，永久航路不回滚。
- 前端由个人快照提供操作与引用。B 只得到 A 的已提交状态和范围 ID，A 只见本人档案、提交和阶段。B 的扫描读数、A 的私人档案均不进对端 HTTP、WS、公共回顾或 NPC 输入。一次性反馈继续按现有回执和接受版本处理。

## 验收方法与结果

| 检查 | 命令与环境 | 结果 |
| --- | --- | --- |
| L04/L05 专项 | `uv run --locked pytest -q tests/domain/test_lighthouse_tide.py tests/api/test_lighthouse_tide.py`，另以 `-k cross_saves` 运行补充用例。使用隔离 SQLite 与 MongoDB 7.0.48 | 29 项通过，其中 8 项领域、21 项 API。覆盖真实进程重启、A/B 的 HTTP 和 TCP WebSocket 投影、NPC 输入、已提交但未收到响应、同 UUID 去重、双连接 CAS 和跨档凭据隔离 |
| 仓储契约 | 设置 `TWOWORLDS_TEST_BACKEND=sqlite` 或 `mongo`，运行 `uv run --locked pytest -q tests/storage/test_repository_contract.py` | 各 44 项通过 |
| Chromium | 安装前端锁定依赖与 Playwright Chromium 后，在 `backend/` 执行 `uv run --locked python -m tests.lighthouse_signal_browser` 和 `uv run --locked python -m tests.lighthouse_tide_browser`。本机浏览器用 `CHROMIUM_PATH` 指定 | L03 独立路径通过。L05 的两个独立会话共用真实 SQLite API 和 WS，390px 视口与桌面分别验证 A/B 操作。两种结局均完成并在刷新后显示正确的公开回顾。两个模块均加入现有 CI 的 SQLite 浏览器验收 |
| 前端 | `npm run typecheck`、`npm run test:unit`、`npm run build`、`npm run format:check` | 476 项 Vitest 及其余检查通过 |
| 后端静态 | `uv run --locked ruff check .`、`uv run --locked ruff format --check .`、`uv lock --check --offline` | 通过 |
| 后端全量 | 配置真实 `MONGO_URI` 与 `TWOWORLDS_TEST_MONGO_IMAGE=mongo:7.0.48` 后执行 `uv run --locked python -m pytest -ra --tb=short` | 全量和 CI 最终统计见 PR 的验证记录 |

正常路径 23 条接受命令。先完成 L03（11 条），再给灯塔供电、查齿轮、选稳流、复位、修钟（累计 16）。A 打开完整潮刻册并提交，B 沿岸细扫、定向复扫、确认航路（累计 21），A/B 共同选择 `guide_now` 或 `wait_tide`（累计 23）。容错浏览器路线先经历错回信、错复位、外缘无交集，再细扫、复扫、主动断电、复电、重采和确认。两个分支均实测 28 条接受命令。领域测试另覆盖 12 轮粗测失败后细扫确认，确认时使用 55 条接受命令。三条预算均低于每档 512 条上限。

## 剩余边界

- 新内容保留内部开发版本，现有发布库和正式素材保持原样。完整 L01/L02、六章表现、正式媒体、实际时长及真机试玩继续待验收。扩展内容无数据库迁移要求；旧程序若回退到早于本次变更的版本，不能加载依赖 1.2.0 的新存档。
- 保留 L03 前后读数展示和结构化动作跨刷新 UUID 恢复两个待办。L05 和 L03 结构化动作在当前页面可按原 UUID 查回执。刷新以真实持久存档恢复当前阶段，刷新前未确认的本地待办未持久化。
- 下一步宜在人工审查这一分支后，再安排 Starline 规则和完整章节演出；本轮交接留在 T17.3.5.3。
