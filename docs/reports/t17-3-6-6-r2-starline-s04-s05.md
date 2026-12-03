# T17.3.6.6-R2 · 星轨遮光核对、机械锁与原子发车

开发基线为 `codex/bootstrap@558b808`。该分支包含 PR #79 的 `7a7b49a` 及 PR #81 的后续体验改动。《末班星轨》1.2.0 仍为内部开发版。本轮只推进 S04/S05，保留 1.0.0、1.1.0、灯塔和现有双人结局。

## 状态与权限

```mermaid
flowchart LR
    S[boarding · 已安装导轨] -->|B 确认灯号| C[蓝色双闪已确认]
    C -->|A 遮光并核对刻痕| A[站台交叉核对完成]
    A -->|A 对位并检查间隙| G[当前间隙证据]
    G -->|A 锁定轨道| L[当前机械锁]
    L -->|B 检查行驶能源并签发| P[当前接近许可]
    P -->|B 发车并消费许可| D[decision · 双人投票]
    G & L & P -->|A 实际改轨| A
    P -->|B 实际改能源| L
```

| 操作 | 角色 | 服务端判定与反馈 |
| --- | --- | --- |
| `verify_station_signal` | A | 导轨已装、B 确认真实灯号、A 已读本人检修记录。选遮光位置与刻痕，由服务端检查可辨灯光节拍。成功写入公共事实，沿用个人快照的观察字段展示核对结果。本站对照和核对细节只给 A。 |
| `set_platform` | A | 交叉核对后允许三个轨道，错误轨道可探索。轨道实际改变会增加 `track_rev`。 |
| `inspect_platform_clearance` | A | 当前必须在二号轨。服务端根据剧本平台缘与轮缘几何计算间隙，验证容许范围，签发当代间隙证据。客户端没有读数字段。 |
| `lock_platform_alignment` | A | 验证本人当前间隙 ID、存档范围、代次与实际轨位，再复验间隙。B 获得机械锁状态与确认动作所需的当前锁引用。 |
| `confirm_approach_check` | B | 验证当前 A 锁与间隙，要求引擎开、声呐关、灯开，能源使用 4/5。A 只收到许可是否就绪。 |
| `dispatch_train` | B | 复验三个证据、实际轨位与能源，把完成记录、许可消费、公共事实和场景推进写进同一个 Save 候选。 |

## 失效与恢复

- `EvidenceContext` 用存档、剧本、内容版本、接受版本和种类生成 UUID5。引用必须是当前证据槽，权限和父引用同时校验。
- 改轨撤销间隙、锁和许可。能源实际变化只撤销许可，并增加 `drive_power_rev`。调回原值会产生新代次。沿用现有每种证据最近一条失效摘要，较早 ID 即使不再留在摘要里也不能使用。
- 旧 R1 内部档可能缺少 S04 事实。仍在 `boarding` 的旧档须实际完成核对后才进入新证据链。已经到站或通关的旧档保留原场景、结局和回执，`s05.dispatched` 不会在读取或继续投票时补造。
- HTTP 和 WebSocket 使用同一份角色投影。B 看不到 A 的间隙数值、间隙引用和原始站台记录。A 看不到 B 的三路能源位和许可引用。新规则禁止共享原始站台记录，旧内部档的共享历史继续校验并保留在库中，其原文从公开视图移除。新动作在现有表单中显示授权选项和中文标签，浏览器只在当前账号和存档的待确认记录中保存必要的结构化命令引用与原请求 UUID。

## 并发矩阵

| 同一起始版本的请求 | 发车先完成 | 另一请求先完成 |
| --- | --- | --- |
| A 改轨 / B 发车 | 发车消费许可。改轨 409，刷新后的决策场景无改轨入口。 | 改轨 200，三项证据撤销。发车 409，回二号轨后旧许可仍返回 `EVIDENCE_STALE`。 |
| B 改能源 / B 发车 | 发车消费许可。另一 B 会话改能源 409，决策场景不再开放配电。 | 改能源 200，保留间隙和锁。发车 409，恢复相同配置仍须领新许可。 |
| 两个 B 会话同 UUID | 一个 CAS 写入，另一个读取相同回执。 | 同一接受版本，无额外里程碑和许可消费。 |
| 两个 B 会话不同 UUID | 一个 CAS 写入，败者 409。 | 更新版本后仍发车返回 `PUZZLE_COMPLETE`，完成档遵循 `SAVE_COMPLETED`。 |

测试使用两个独立 HTTP TestClient、真实的两条仓储连接和比较写入前的同步栅栏。栅栏只控制两份候选抵达 CAS 的次序，SQLite/MongoDB 的原子提交与冲突判定仍走真实实现。进程恢复测试在数据库提交后、HTTP 回复前杀掉服务，再用原请求重试和读取双方快照。

## 验证入口

- 从 `backend` 执行 `uv run --locked python -m pytest tests/domain/test_starline_approach.py tests/api/test_starline_approach.py -q`，设置真实 `MONGO_URI`。专项覆盖权限、跨档与跨版本引用、往返配置、四种竞速结果、双 UUID 和进程恢复。
- 从 `backend` 执行 `uv run --locked python -m tests.starline_endings_browser --storage sqlite` 或 `--storage mongo`。复用 CI 的现有双浏览器矩阵，两个结局都从 S02/S03 真实操作开始。
- 阅读顺序为 `starline_approach.py` 的 `apply()`、`_dispatch()`，再看 `puzzle_configuration.py` 的代次更新、`projection.py` 的授权行动，最后看 `test_starline_approach.py` 的两客户端栅栏。CI 结论以本 PR 的最终 Checks 为准。

本机证据包括星轨与证据模型领域回归 157 项、SQLite/MongoDB API 专项 16 项、双方各走两种结局的双浏览器验收及 592 项 Vitest。TypeScript、生产构建、Prettier、Ruff 与 uv 锁检查通过。发布内容盘仍使用本地既有配置，这组验收使用独立测试媒体、SQLite 文件和随机 MongoDB 测试库。

T17.3.6.6 仍是开放检查点。正式素材授权、四档持续性能、iPhone/Android 真机和人工签核继续单独跟踪。
