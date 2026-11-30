# T17.3.6.2 · 星轨站台与驾驶室 GLB 评审

基线为 `codex/bootstrap@99f75041d93d37760f9f9239b153f313bf6ea4a3`。PR #71 的 3D 宿主和 #72 的房间修复都已合并。两个独立的星轨样板已进入可选游戏视图，源工程可重新导出。美术认可、实机帧率及正式素材签核仍待验收。

## 画面走查

| 视角 | 桌面横屏，1280 × 800 | 竖屏视口，390 × 844 |
| --- | --- | --- |
| A · 旧站台 | ![轨道、站钟与两台设备](t17-3-6-2/a-desktop.png) | ![竖构图中的闸杆与道岔台](t17-3-6-2/a-portrait.png) |
| B · 驾驶室 | ![前窗、拱形隧道与能源面板](t17-3-6-2/b-desktop.png) | ![竖构图中的驾驶台与设备入口](t17-3-6-2/b-portrait.png) |

截图取自实际游戏路由中的 WebGL 画布和可点热点，表头为浏览器视口尺寸。A 从站台侧后方沿暖黄顶灯看向站钟和轨道，近处的道岔手柄、闸轴、站台护边构成三个距离层次。竖屏保留两台设备，远端站名缩小，读牌不构成玩法前提。

B 从仪表后方透过雨刷、窗框看向冷蓝色隧道。青绿屏幕与刻度盘是近景焦点。首轮检查发现竖屏裁掉能源面板按钮左缘，现对窄画幅平移机位和视线，复测按钮完整可点击。两侧共用旧漆钢和黄铜材质语言。车窗细节、材质磨损与最终气氛仍需美术负责人在目标屏幕审查。

## 资产与可复现导出

- 两份可编辑的米制 Blender 4.3.2 工程及原始 PNG 在 [survey 源目录](../../art-src/starline/1.2.0/survey)。图像也已打包进工程。
- 两个 [glTF 2.0 二进制场景](../../frontend/src/3d/assets/starline) 使用 Y-up、单位缩放和独立的 `env / devices / anchors / lights_ref` 节点。静态同父网格在导出副本中合批，保留设备轴心和可见性节点。纹理内嵌，角色包可以单独解析。
- [逐文件资产清单](../../art-src/starline/1.2.0/survey/manifest.json) 含作者、原工程、来源、样板使用范围、LOD、字节数和 SHA-256。几何、磨损纹理、站牌和屏显均在本次创建。审查者留空，待负责人签核。GLB 随前端提供，掌握静态 URL 即可取到通用布景，因此包内只含可公开的模型和仪表装饰。私人线索、私人读数继续由服务器角色投影提供。
- `steel_painted`、`brass_salt` 复用表面纹理与顶点色，各材质分别设置金属度、粗糙度；站台窗使用 `glass_frost`。色图使用 sRGB，本轮用标量材质参数和几何法线，无独立法线或 ORM 图。

从仓库根目录可分别执行，最后一个参数是导出的目标文件。在 Blender 4.3.2 下从两份保存的工程重新导出，经 SHA-256 比较分别与提交的 GLB 一致。

```sh
blender -b art-src/starline/1.2.0/survey/a/starline_survey_a_v001.blend --python-exit-code 1 --python art-src/starline/1.2.0/survey/export_glb.py -- /tmp/platform.glb
blender -b art-src/starline/1.2.0/survey/b/starline_survey_b_v001.blend --python-exit-code 1 --python art-src/starline/1.2.0/survey/export_glb.py -- /tmp/cab.glb
```

Windows 可把输出换成个人临时目录的绝对路径。查看游戏时，按[本地双人试玩指南](../playtest/local-play-guide.md)建立开发存档，并按[3D 开发服务器启动步骤](../design/t17-3-6-3d-art-direction-and-runtime-plan.md)进入星轨游戏页。在各自的 URL 末尾加 `?preview=3d`。移去该参数可返回普通游戏视图。

## 热点与加载边界

| 角色 | 设备模型 | 空节点 | 点击后的现有面板 |
| --- | --- | --- | --- |
| A | `devices/echo_gate` | `anchors/anchor_echo_gate` | 回声闸，`#device-echo_gate` |
| A | `devices/platform` | `anchors/anchor_platform` | 站台道岔，`#device-platform` |
| B | `devices/power_panel` | `anchors/anchor_power_panel` | 能源面板，`#device-power_panel` |

从 [角色映射与加载器](../../frontend/src/3d/scenes/starline.ts) 读起。角色决定唯一请求的 GLB，`personal.devices` 决定可显示的热点。例如 A 点击道岔时，Three.js 只负责把模型上的标记投影到按钮位置，按钮聚焦原有设备表单。改变配置仍需玩家通过已有命令提交。刷新后重新从已授权快照恢复闸位、回声灯及接轨状态。

[StationPreview](../../frontend/src/3d/StationPreview.vue) 中止离页时的下载，对已经开始解析的过期结果也执行释放。[宿主](../../frontend/src/3d/core/host.ts) 管理相机、帧循环、resize、后台暂停、减少动态和上下文。资源释放按共享实例去重，包括解码像素。主动丢失 WebGL 或模拟 GLB 下载失败后，原场景和设备面板仍可使用，点击重试会换用新画布。

默认生产构建只有一个入口 JS，无 Three.js 分包或入口 GLB 引用；Vite 会把 GLB 文件输出到构建目录。显式启用构建时，仅在预览路径按需加载 Three.js 分包，约 577 kB，gzip 约 149 kB，触发 Vite 500 kB 提醒。两种构建的 PWA 预缓存清单均已核查，不含 GLB 或 Three.js 分包。无新增依赖。

## 性能预算与测量

| 资产 | GLB 字节 | 全量三角面 | 隐去远景小件后三角面 | 全量材质图元数 |
| --- | ---: | ---: | ---: | ---: |
| A 站台 | 1,394,612 | 13,378 | 10,222 | 20 |
| B 驾驶室 | 957,580 | 8,722 | 6,334 | 18 |

每个场景有 2 张独立图像，金属表面 256 × 256、站牌或屏幕 512 × 256。以 RGBA8 加完整 mip 链估算，每侧约 1 MiB。若驱动将 GLB 中全部 7 个采样引用分别上传，保守上界约 3 MiB；该估算仅针对图像，不含画布、深度缓冲和几何。全量资产已低于最低档 30k 三角面、30 draw calls 和 24 MiB 纹理预算。

运行时先限制 DPR，慢帧持续时逐步降至 0.6，仍超预算则关闭局部点光源并隐藏远景枕木、细管等次要构件，保留近处设备、锚点和可操作表单。无动态阴影、粒子或后处理。

| 角色与视口 | 首次可交互 ms | 采样帧数 | p95 ms | 峰值 draw calls | 意外上下文丢失 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A · 横屏 | 1512 | 841 | 233.3 | 16 | 0 |
| A · 竖屏 | 804 | 2170 | 83.3 | 19 | 0 |
| B · 横屏 | 640 | 998 | 166.7 | 16 | 0 |
| B · 竖屏 | 707 | 2601 | 66.7 | 16 | 0 |

每组为 Linux Chromium 156 软件 WebGL2（SwiftShader）90 秒。首次可交互从当前导航开始计至脚本观察到可用按钮，包含页面、快照和 GLB 加载。p95 采用相邻 requestAnimationFrame 的墙钟间隔；draw calls 为每帧索引绘制调用的观测峰值。这里的手机尺寸来自桌面浏览器调整视口。PC 高/标准目标均为 16.7 ms，手机标准/低功耗均为 33.3 ms；这四组软件渲染的 p95 均超目标。实机 GPU、十分钟热稳定性及正式美术验收待测。[原始采样](t17-3-6-2/metrics.json)

## 验证与交接

| 实际命令或步骤 | 结果 |
| --- | --- |
| frontend 下 `npm run typecheck`、`npm run format:check` | 通过 |
| frontend 下 `npm run test:unit` | 30 个文件、495 项通过，包含按角色检查实际 GLB 层级、内嵌 PNG 和释放共享对象 |
| frontend 下 `npm run build`、`VITE_STARLINE_3D=1 npm run build` | 两种构建通过，显式启用构建的分包大小提醒见上文 |
| 开发服务器 `npm run dev -- --port 5199 --strictPort`，根目录 `CHROMIUM_PATH=/usr/bin/chromium SAMPLE_SECONDS=90 backend/.venv/bin/python frontend/e2e/starline_3d.py` | 双角色走真实 WebGL 与应用路由，使用确定的 HTTP/WS 个人快照夹具；检查包选择、全部热点、刷新、失败重试、上下文丢失以及离页销毁 |
| Blender 后台重开与重导出、逐文件哈希、Ruff、`git diff --check` | 通过 |

复核文件可按以下顺序阅读。

1. [资产清单与角色工程](../../art-src/starline/1.2.0/survey/manifest.json)、[导出脚本](../../art-src/starline/1.2.0/survey/export_glb.py)、两侧的四张源纹理及两个 GLB。
2. Three.js 的角色映射、场景宿主和 Vue 预览组件；[PWA 构建](../../frontend/pwa/build.ts) 和根目录 `.gitattributes` 分别控制预缓存与二进制文件处理。
3. [单元测试](../../frontend/tests/starline-3d.spec.ts)、[双角色浏览器验收](../../frontend/e2e/starline_3d.py)、本报告旁的四张截图和原始数据。
4. [开发任务清单](../04-开发阶段与任务清单.md) 和 [交接记录](../开发进度与交接.md)。

本轮审查集中在可选布景与呈现。真实配对从 S02 到 S03 的业务验收沿用[上一阶段记录](../design/t17-3-5-5-starline-s03-local-playtest.md)，本轮浏览器使用夹具，不计入真人或后端端到端验收。待人工审查后再决定 T17.3.6.3 排期。
