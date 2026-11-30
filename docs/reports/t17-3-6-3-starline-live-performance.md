# T17.3.6.3 · 星轨 S02/S03 实时 3D 表演与双人验收

基线为 `origin/codex/bootstrap@1edc609`（PR #73）。分支为 `codex/t17-3-6-3-starline-live-performance`。在星轨 1.2.0 的存档页打开 `?preview=3d`，可一边使用现有操作面板，一边查看服务器确认后的三维反馈。

## 两端能看到什么

| 环节 | A 站台 | B 驾驶室 |
| --- | --- | --- |
| S02 | 回声闸与本人挡片转到确认位置 | 本侧声呐可用灯和授权回声曲线随确认状态变化 |
| S02 复核 | 公共指示环显示已验证 | 同样的公共指示，仍可查看本侧读数 |
| S03 测量 | 本人选中的参照标记出现在设备旁 | 开批反馈和近端、远端两个独立采样刻度 |
| S03 复核、发布、安装 | 复核变灯，发布后出现施工位置标圈，安装后导轨接入 | 相同的公开进度，驾驶室仍使用本侧镜头 |

曲线和近远端采样标记只由 B 的角色投影生成。A 的标记只使用本人已选项的顺序。3D 映射不接收维修图、标记详情、测量候选、读数文案、批次和样本 ID。现有角色投影和 GLB 文件保留。施工位置取服务端已发布的 `segment`。成功复核由已确认快照中的阶段变化触发，错误采样不产生完成反馈。

## 数据流与阅读顺序

1. [Game Store](../../frontend/src/stores/game.ts) 接收现有 HTTP 命令确认或 WebSocket 快照。直接确认标注 `from_command`，恢复后的快照沿用 `restored`。
2. [Game](../../frontend/src/views/Game.vue) 和 [StationPreview](../../frontend/src/3d/StationPreview.vue) 以会话、存档、角色和剧本版本为边界管理宿主。场景内更新共用画布和设备热点。
3. [starline-live.ts](../../frontend/src/3d/scenes/starline-live.ts) 筛选角色字段，并由 `starlineCue` 从相邻版本判断是否演出。初始加载、恢复、补读和版本跳跃直接绘制最终状态。同版本重复到达不重播。进入 boarding 时可以播放已确认的安装演出，其他换场会取消旧反馈。
4. [starline.ts](../../frontend/src/3d/scenes/starline.ts) 加载原有 GLB，[starline-effects.ts](../../frontend/src/3d/scenes/starline-effects.ts) 更新指示环、挡片、标记和曲线，[host.ts](../../frontend/src/3d/core/host.ts) 在现有 Three.js 渲染循环中执行短促反馈。后台、断线与减少动态效果会中断演出。静态档仍在状态变化时按需绘制，WebGL 故障时可继续使用原操作面板。
5. [前端单测](../../frontend/tests/starline-live.spec.ts) 验证角色映射、重复快照、换档与静态状态。[双浏览器脚本](../../backend/tests/starline_survey_browser.py) 验证真实 SQLite、HTTP 和 WebSocket 下的合作轨迹。CI 将 3D 轨迹加入原 SQLite 浏览器验收任务。

例如，B 在 A 断网时发布施工位置。B 播放发布反馈，A 重连后直接显示施工标圈。A 安装成功后，两侧切到接轨后的场景。动画不提交动作，也不决定存档版本。

## 复现

安装项目锁定的 Python、Node 依赖及 Playwright Chromium 后，在 `backend` 运行 `uv run --locked python -m tests.starline_survey_browser --3d`。可用 `CHROMIUM_PATH` 指定本机 Chromium 系浏览器。脚本启动临时 SQLite 和测试发布库、API、Vite 及两个独立浏览器上下文。它从两人检查设备开始，执行错误采样与正确复核，完成测量批次，检查角色私有画面，让 A 离线并由 B 发布，再恢复 A、安装导轨并刷新两边。脚本比较 WebGL 画布绘制的像素，并检查装置反馈、公开阶段、无历史重放及 390 px 视口。

手动复现按 [本地试玩指南](../playtest/local-play-guide.md) 启动独立试玩环境。在两个独立浏览器会话创建或打开同一个星轨 1.2.0 存档，各自加 `?preview=3d`。可用 `&quality=mobile-low` 查看低画质，或在浏览器启用减少动态效果查看无动画状态。移除预览参数可使用原页面。

## 验证与限制

- 前端 `npm run typecheck`、`npm run test:unit`、`npm run build`、`npm run format:check` 通过。Vitest 为 31 个文件、510 项通过，其中 3 项为本轮新增。
- 开启 `VITE_STARLINE_3D=1` 的生产构建通过。延迟加载的 3D JS 为 585.29 kB，gzip 151.88 kB，Vite 报告超过默认分块告警阈值。现有依赖与 GLB 未增加；本轮效果只新增几何体与顶点数据，不新增纹理、光源、阴影或额外的渲染循环。
- 原双浏览器 `python -m tests.starline_echo_browser` 和 `python -m tests.starline_survey_browser` 均通过，覆盖原有界面和操作路径。
- `python -m tests.starline_survey_browser --3d` 通过。Windows Chrome 158.0.8127.38 使用 SwiftShader WebGL2，两端采用独立认证上下文和真实 SQLite。A 为 390×844，B 为桌面视口。两端第 23 版均显示已安装，刷新不重放。A/B 观察到的渲染峰值分别为 26/23 次 draw calls、14,382/10,306 个三角面。
- 安装验收检查两端画布实际变化、公开状态、刷新后的最终进度及安装演出至多一次。后台 HTTP 补读有可能早于 WebSocket，恢复快照只绘制最终画面。单测独立验证连续实时确认可触发安装演出。
- 3D CI 使用完整 Chromium 的无头模式。恢复时切回离线的玩家页面，并定时检查实际网络与 WebSocket 状态。3D 错误轨迹核对命令响应的业务错误码；原 2D 轨迹继续核对界面错误提示。
- Windows S02/S03 领域与 API 专项中，65 项通过、2 项失败、8 个 MongoDB 参数未执行。本机 Docker 引擎未连接到可用 MongoDB。基线 `1edc609` 的同两项断连测试也失败。基线失败为服务器就绪探测 `ConnectTimeout`；任务分支探测重试后走到故意终止进程的步骤，HTTPX 返回 Windows `ReadError [WinError 10054]`。两项为 `test_echo_process_restart_and_lost_capture_response[sqlite]` 和 `test_survey_publication_survives_lost_response_process_restart_and_socket_reconnect[sqlite]`。
- 后端 `ruff check src tests`、`ruff format --check src tests` 通过。扩大到本机整个后端目录时，未纳入 Git 的 `work/probe_talk.py` 报未使用导入。
- 沿用 PC 60 FPS 和手机 30 FPS 目标，手机低功耗上限为 30,000 三角面、30 draw calls、24 MiB 估算纹理驻留。通过现有 GLB 纹理预算回归，两份原资产保守估算各约 6 MiB。本轮效果不使用纹理。手机实体设备和真实 GPU 的持续帧率待验。

下一候选 T17.3.6.4 为预渲染剧情动画系统。按独立任务接入手势、跳过、字幕与重连续接验收。
