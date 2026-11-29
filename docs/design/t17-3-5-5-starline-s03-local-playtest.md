# T17.3.5.5 · 末班星轨 S03 本地双人试玩

基线为 PR #69 合并提交 `3a2b46210ba82eebf6c487c8e2feaed8cf9286fe`，包含最终修订 `f0c69e5`。参与者从 [Windows 指南](../playtest/local-play-guide.md)开始，观察者使用[空白记录表](../playtest/starline-s03-playtest-checklist.md)。

## 实现与阅读顺序

1. [Demo 生成器](../../backend/src/twoworlds/demo_content.py)在独立目录生成灯塔 1.0.0、星轨 1.0.0、1.2.0，包含 28、25、25 项合成媒体，逐版本校验登记、SHA-256 和规则。Windows 生成清单使用可移植相对路径。Linux 的临时目录默认权限曾令非 root 容器读不到发布库；现在生成目录可遍历，合成发布子树可读，容器继续只读挂载。覆盖及模式隔离测试见[内容测试](../../backend/tests/test_demo_content.py)。
2. [书架状态](../../frontend/src/stores/library.ts)和[书架页面](../../frontend/src/views/Library.vue)按真实目录生成卡片。Demo 新房间允许明确选择版本，已有房间继续绑定原档。回归见[书架测试](../../frontend/tests/pairs-library.spec.ts)。[定位面板](../../frontend/src/components/game/StarlineSurveyPanel.vue)向 B 显示当前批次短号、重采影响及等待 A 的原因，两端可识别试玩终点。服务端承担全部规则和权限判断。
3. [本地 Demo 浏览器入口](../../backend/tests/starline_local_demo.py)从两个独立 Cookie 会话的注册页面开始，经控制台验证码注册、复制邀请、加入房间、选择版本，再复用 [S03 网页操作](../../backend/tests/starline_survey_browser.py)。全程通过网页推进。A 看自己的维修图，B 看自己的候选；真实断网后恢复 WebSocket，重启后从同一 SQLite 卷读回两个视角。[CI](../../.github/workflows/ci.yml)分别安排 Windows 原生和 Linux Compose 路径。

## 实际验证

| 项目 | 命令及证据 |
| --- | --- |
| Linux 原生 SQLite | 在 backend 执行 `uv run --locked python -m tests.starline_local_demo`。两个 Chromium 会话从注册进入同一存档。含试错路径接受 23 次操作，双方刷新、后端进程重启后仍为进度 23、S02 已复核、施工位置 bridge_2、boarding。 |
| Linux Docker Compose | 依[指南](../playtest/local-play-guide.md)生成包并启动。隔离工程 `tw55-qa` 执行 `uv run --locked python -m tests.starline_local_demo --compose`，实际通过同一流程。前端为 Nginx，两个宿主端口仅绑定回环。本机首次构建下载依赖时因代理 CA 未受信失败；复验只在本机构建步骤挂载系统 CA，继续校验 TLS。 |
| 规则、API、发布包 | `uv run --locked pytest -q tests/domain/test_starline_survey.py tests/api/test_starline_survey.py tests/test_demo_content.py tests/test_demo_compose.py`，51 项通过。包含无近测/无参照、换批、配置往返、已发布工位持久化、私密投影和真实 SQLite/MongoDB。 |
| Windows 原生 SQLite | Windows Server 2022 runner，`uv run --locked python -m tests.starline_local_demo`。[真实 Chromium 作业](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/actions/runs/46268206989/job/141362998023)通过，两边从注册走到重启后 v23。首轮 Windows 冷启动时 HTTP 连接超时；探针改为有时限的重试，仍需服务响应成功才开始操作。 |
| 仓储 | 分别设置 `TWOWORLDS_TEST_BACKEND=sqlite` 和 `mongo`，执行 `uv run --locked pytest -q tests/storage/test_repository_contract.py`。本机 SQLite 44 项、真实 MongoDB 7.0.48 44 项通过。 |
| 后端全量 | `uv run --locked pytest -q --tb=short`。本机首轮 1,995 过、2 败。SQLite/Mongo 两项既有进程中断用例在旧 WS 首次 recv 时未立即抛出 ConnectionClosed。原断言、WS 和存档服务与基线一致；原样单跑 `tests/api/test_command_restart.py` 两项均过。保留首轮结果，复跑与最终 CI 见 [PR #70](https://github.com/ajsjsjjbshshsj/two-worlds-agent-game/pull/70)。 |
| 前端与静态 | 本机 `npm run test:unit` 484 项通过；`npm run typecheck`、`npm run build`、`npm run format:check`、`uv run --locked ruff check .`、`uv run --locked ruff format --check .`、`uv lock --check --offline`、Demo Compose config、文档相对链接与 `git diff --check` 通过。 |

## 试玩边界

从新存档走标准路径需 13 次成功操作，最后一项为 A 安装导轨。这里停在 boarding；1.0.0 原有结局可在单独房间体验。本阶段沿用 S02/S03、两角色投影和同档版本锁定，未变更剧本、存储协议或生产配置。已接受操作可以恢复；页面刷新前尚未确认的结构化请求编号只保存在原页面。Windows Docker Desktop 在参与者机器上的首次启动、Chrome 与 Edge 搭配、真人解谜用时、交流体验和素材品质仍待现场记录。
