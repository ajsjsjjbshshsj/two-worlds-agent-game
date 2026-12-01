# T17.3.6.4.2 · 播放器与页面生命周期

PR #75 已合并，开发基线为 `cad3a05225470509bd7de1352abdd09a37b07acf`。本轮将纯调度器接入 Game 页面。正式剧情资源发布以及整个 T17.3.6.4 的综合验收仍待后续。

## 数据流与权限

1. `Game.vue` 将当前路线对应的个人快照、会话代与同步状态交给 `GameCutscenes.vue`。新档、后台和断网停止当前播放并清队列，Store 完成权威恢复后由调度器重新建立基线。同版、旧版、版本跳跃和恢复快照不会触发历史演出。
2. `catalog.ts` 将星轨 1.2.0 的公开接轨里程碑映射到 A、B 各自的 cue。只有服务端已返回当前角色、版本与场景的 cue 才入队。播放器再从当前投影选择资源，角色切换后旧播放失效。
3. `CutscenePlayer.vue` 使用浏览器原生媒体。公开样片默认为静音，A 可主动播放授权音效。字幕根据视频的 `currentTime` 及 `timeupdate`、`seeking` 变化。自然结束、手动跳过和静帧继续只推进演出队列，游戏命令与存档状态由现有 Store 和服务端负责。
4. 减少动态效果、浏览器节流量模式或报告内存不超过 2 GiB 时直接使用静帧。视频错误则回退静帧和文字，图片错误使用公开样片首帧。声音错误不影响视频。应用保持可操作。
5. `media-player.ts` 在播放结束或取消时解绑监听、暂停、移除 `src` 并重置媒体元素。私有音频与静帧按需走现有 Cookie 鉴权、大小限制及 `no-store` 下载。退场、资源丢失授权或播放结束时取消请求并撤销 Blob URL。每次仅运行一段视频，音效由用户触发，未增加 AudioContext 或视频框架。

后端现行媒体白名单只支持音频和图片。视频使用已有原创公开 WebM，备用 PNG 是同一素材的首帧。分发私有视频、可发布片源、正式时码字幕和多事件、多剧本覆盖仍待独立审查。本轮的两条时段字幕是公开接轨事件的技术样例。

## 验证

- 浏览器命令在 `backend` 运行 `uv run --locked python -m tests.starline_cutscene_browser`。两个真实 Chromium 上下文和 SQLite 各自登录，完成 S03 至 v23。A 的视频自然结束并播放授权音效，时间轴展示两条字幕。B 的 reduced-motion 不挂载视频，使用受保护静帧，访问 A 音效得到 404。再次刷新两端均恢复到 v23，未触发历史播放。
- 同命令加 `--interrupt` 验证真实浏览器断网、恢复和重读权威版本，及取消后媒体释放。新增浏览器流程纳入 SQLite CI。
- Vue 与媒体适配层单测覆盖跳过、顺序、视频解码错误、音频加载与解码错误、切档、切角色、旧回调、后台、离页、节流量模式和资源释放。JSDOM 使用真实 DOM 媒体元素和可控事件，浏览器解码由双浏览器测试验证。
- 本机前端全量 33 个文件、569 项通过，包括本轮新增 10 项。`npm run typecheck`、`npm run build`、`npm run format:check`、`ruff check .`、`ruff format --check .` 和 `git diff --check` 通过。后端媒体、字幕与操作音效的 SQLite 专项 59 项通过，本机筛出的 44 项 Mongo 变体由 GitHub CI 覆盖。
- 生产构建的公共 WebM 为约 8.07 kB，备用 PNG 约 8.95 kB。自动化检查观察到播放器停止时清空元素源并撤销 Blob，尚无手机硬件性能或续航测量。

## 阅读顺序

先看 `Game.vue` 中的 `GameCutscenes`，然后看 `GameCutscenes.vue` 的 `synchronize()` 和 `finish()`。接着读 `catalog.ts` 的授权交集、`CutscenePlayer.vue` 的卸载流程和 `media-player.ts` 的 `release()`。最后看 `tests/cutscene-player.spec.ts` 和双浏览器入口。

本轮验证使用 Chromium。移动 Safari、触屏硬件长时间性能、生产私有视频和正式美术资源留待后续验收。
