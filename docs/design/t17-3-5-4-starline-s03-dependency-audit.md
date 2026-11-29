# T17.3.5.4 · Starline S03 上游依赖审查

**结论：S03 受 S02 阻塞。** 当前正式规则无法生成持久化的 `echo_profile_verified`。审查以 PR #66 已合并的远端 `codex/bootstrap@1c128d6ba390c00ff3e2dc2fef0734d065b865c2` 为准。开始时工作区干净。

## 契约与实现差距

| 审查边界 | 基线证据 |
| --- | --- |
| S03 的进入条件 | 在 `survey` 中，A/B 已分别读站台日志和功率板，且 S02 已留下真实的 `echo_profile_verified`。之后每次采样还要核对当前东闸、挡片、声呐、引擎及功率预算。[四个 P0 契约第 5 节](t17-3-4-p0-rule-contracts.md#5-s03--双参照定位与测量批次) |
| 版本化内容与动作 | 基线只包含 Starline 1.0.0，声明了回声闸及功率板。它没有挡片、回声轮廓采样动作或 S02 完成事实。现有 `scan_track({})` 通过旧前置后直接公开 `bridge_2`。[Starline 1.0.0](../../backend/src/twoworlds/content/scripts/starline/1.0.0.json#L451) |
| 视觉与角色投影 | `echo_available` 是 B 在 `survey` 中的即时可用提示，由东闸、声呐开及引擎关计算。它不包含轨道窄峰与候车厅反射的辨别结果，也没有可持久保存的样本或接受版本。现有规则文字同样只报告通道可用于勘测。[视觉投影](../../backend/src/twoworlds/domain/visuals.py#L59) · [Starline 规则](../../backend/src/twoworlds/domain/mechanics/starline.py#L60) |
| 已有证据基础设施 | `StarlinePuzzles` 有 S03 和 S05 两个槽。S03 的批次、参照、近/远样本、验证与发布模型已建好，可校验样本先后与关联。现有闸位和能源变化可推进 `survey_rev`。这些是供后续使用的状态结构，当前没有 S02 证据槽位或规则入口。[证据模型](../../backend/src/twoworlds/domain/puzzles.py#L762) · [代次更新](../../backend/src/twoworlds/domain/puzzle_configuration.py#L40) |

基线源码搜索 `git grep -n -E 'echo_profile_verified|set_echo_baffle|capture_echo_profile' HEAD -- backend frontend` 无匹配。纸面原型已将挡片操作与轮廓采样列为待开发，并明确把 S02 完成和回声可用分开。[纸面原型 S02](t17-3-2-dual-player-paper-prototype.md#s02--把回声送出去10-分钟)

## 建议先单独完成 S02 的哪一小步

1. 为扩展版新增独立的 Starline 开发内容版本，沿用 1.0.0 的日志、东闸与功率预算。给 A 增加受角色、场景和站台记录约束的 `set_echo_baffle({position})`，由内容定义挡片位置及其对候车厅反射的影响。
2. 给 B 增加 `capture_echo_profile`。由服务端根据当前东闸、挡片和能源计算回声轮廓。B 看到可读的宽散反射或轨道窄峰，只有能辨明轨道来源的样本才可完成 S02。失败不写完成标志或成功回执，可纠正挡片或供电后再采样。
3. 将可信回声证据及 `echo_profile_verified` 同次写入 Save CAS，关联剧本版本、相关设备条件和接受版本。A/B 可恢复已验证的进度，原始读数归 B、挡片细节归 A。S02 的首次复核长期保留，后续 S03 仍分别检查当前采样条件，不能只凭历史标志启动测量。
4. 优先验收 A/B 真动作路径、挡片或能源条件错误时拒绝、错角色拒绝、相同 UUID 复用、配置变更与采样的 CAS 竞争，以及保存重开后的恢复。验证跨角色 HTTP/WS 返回只给授权状态，并保留 Starline 1.0.0 的旧行为。S02 取得这些证据后，再启动 S03。

建议的上游任务止于回声轮廓验证，后续的双参照测量、施工发布与 S05 另有独立验收。

## 实际核验

- 用版本加载器读取实际 Starline 1.0.0。经真实规则入口依次执行 A 查日志、B 查功率板、A 开东闸、B 开声呐并关引擎，B 的 `echo_available` 从 `false` 变为 `true`。第 4 版仍在 `survey`，`track_scanned=false`，序列化存档中没有 S02 证据。
- 在上述状态尝试 `set_echo_baffle` 和 `capture_echo_profile`，规则均返回 `UNKNOWN_ACTION`。另核对旧版 B 的 `scan_track({})`，第 5 版直接公开 `bridge_2`，序列化存档中仍无 S02 证据。这条独立观察用来复现 1.0.0 的既有行为。
- 在 `backend/` 执行 `uv run --locked pytest -q tests/domain/test_starline.py tests/domain/test_puzzle_foundation.py tests/domain/test_visual_projection.py`，**138 项通过**。这些用例验证已有规则、模型与投影。S02 的存档、API、双库、双浏览器验收仍待实现后执行。

本轮提交依赖报告、任务清单和交接三份文档。S03 停在依赖检查点，等待明确授权实施最小 S02。
