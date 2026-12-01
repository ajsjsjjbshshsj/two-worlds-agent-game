# T17.3.6.3-R1 · 命令回执与实时 3D 演出去重

在开放的 [PR #74](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/74) 上修复。修复前 PR HEAD 为 `3dfa8da`，目标分支为 `codex/bootstrap@1edc609`。

## 根因与处理

原先 `gameApi.submit()` 校验回执，再只返回游戏快照。Store 因此无法区分首次接受、幂等重试和更晚的服务器快照。它还允许同版本 HTTP 响应覆盖先到的 WebSocket 快照，重新标记 `from_command`。

[game.ts API 客户端](../../frontend/src/services/game.ts) 保留快照、`duplicate` 和 `acceptedVersion`，继续校验请求 ID、版本和授权声音。重复回执附带操作音效时仍拒绝响应。回执元数据只在前端处理。

[Game Store](../../frontend/src/stores/game.ts) 中的 `send` 用提交时和返回时的会话、存档、角色及版本核对响应。只有首次提交、服务器首次接受、快照版本等于接受版本且恰好比当前版本高一版时，才加 `from_command`。历史回执、跨页恢复和跳版应用最新状态，但清除历史操作音效。等于或低于当前版本的回复可以确认原操作，保留已接收的世界状态。若同版本 WebSocket 先到，首个合法 HTTP 回执可以附上一次该版本专属的操作音效，同时保留 WebSocket 的来源标记。声音侧按当前版本和授权资源核对。

例如 A 在第 22 版发送安装。服务器写入第 23 版后，A 丢失响应。A 用原 UUID 重新提交，服务器返回 `duplicate=true` 及第 23 版。A 直接绘制导轨完成状态。B 若已收到第 23 版，继续显示已安装场景。两边都可刷新回到第 23 版。若同页重试才被服务器首次接受，保留已有声音行为，3D 仍不把它标记为即时命令演出。

3D 继续用 [角色映射](../../frontend/src/3d/scenes/starline-live.ts) 和 [效果层](../../frontend/src/3d/scenes/starline-effects.ts) 的角色、存档和连续版本条件。初载、换档、断线恢复、重复版本、跳版和减少动态效果均沿用原保护。规则、UUID 和幂等协议、访问权限、剧本与 GLB 保持原样。

## 验证

- 修复前专项回归复现 7 项失败，其中重复回执和 WebSocket 先到的测试直接观察到错误的 `from_command`。修复后前端 31 个文件、530 项单测通过，比 PR 原基线增加 20 项。`npm run typecheck`、`npm run test:unit`、`npm run build`、`npm run format:check` 通过。
- 开启 `VITE_STARLINE_3D=1` 的生产构建通过，既有 3D 分包体积告警仍在。
- 回归覆盖非法或错配回执、双通道先后顺序、过期响应、非连续版本、原 UUID 重试和换档隔离。星轨测试将真实 Store 输出送入 3D 状态映射，检查已安装画面、首次演出、重复回执静默和 A/B 私有演出分离。
- Windows Chrome 双会话的丢响应专项通过。SQLite 只提交一次，重试带原 UUID 且回执为重复。A/B 安装演出计数为 0/1，两端画布均更新，刷新恢复到第 23 版且不重播。
- Windows S02/S03 领域与 API 选择 SQLite 的组为 65 通过、2 失败、8 个 MongoDB 参数未执行。`test_echo_process_restart_and_lost_capture_response[sqlite]` 与 `test_survey_publication_survives_lost_response_process_restart_and_socket_reconnect[sqlite]` 在目标分支也失败。目标分支在启动探测报 `ConnectTimeout`，PR 分支在故意终止测试服务器后报 `ReadError [WinError 10054]`。
- 后端 `ruff check src tests`、`ruff format --check src tests` 通过。

## 复现与阅读顺序

先读 [API 回执](../../frontend/tests/operation-audio.spec.ts)、[并发顺序](../../frontend/tests/game-websocket.spec.ts)，再读 [Starline Store 到 3D 验证](../../frontend/tests/starline-live.spec.ts)。在 `backend` 执行 `uv run --locked python -m tests.starline_survey_browser --lost-install-response`。脚本实际提交命令并读取服务端成功回执，由 Playwright 丢弃 A 的响应，暂时拦住 A 的同期存档更新，B 仍通过原服务看到接轨。随后 A 点击原 UUID 确认，测试核对同一请求体、重复回执、SQLite 仅一条该命令回执、两端画布和刷新结果。正常 3D 轨迹继续使用 `--3d` 参数。

实体手机与 GPU 持续性能仍待验证。T17.3.6.4 为后续独立环节，关注预渲染故事片段的跳过、字幕与恢复。

## T17.3.6.3-R1-E2E · 双浏览器安装演出断言

丢响应专项按真实 WebSocket 连接记录快照版本。安装前确认 B 当前连接已收到第 22 版，随后在同一连接等待第 23 版和 `installed` 演出。测试只在这段期间阻止 B 的存档 GET 响应交付，包括拦截前已发出但尚未交付的请求。真实连接和服务器状态照常更新。B 的演出在 A 重试前验证。

原 UUID、完整请求体、重复回执、SQLite 单条接受回执和双端刷新后的状态继续核对。最终演出次数必须为 A/B `[0, 1]`。普通 `--3d` 轨迹保留原有断言，继续覆盖 HTTP 或 WebSocket 先到时的最终画面。等待以版本、演出和界面事件为条件。

本机 Windows Chrome 158.0.8127.38 连续三次执行 `uv run --locked python -m tests.starline_survey_browser --lost-install-response` 均通过。每次都观测到 B 的实时第 23 版、A/B `[0, 1]`、单次 SQLite 提交和双端刷新到第 23 版。前端 530 项单测、类型检查、生产构建、格式检查及浏览器脚本 Ruff 检查通过。
