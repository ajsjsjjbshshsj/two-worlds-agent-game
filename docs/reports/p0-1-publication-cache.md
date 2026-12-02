# P0.1 · 发布内容缓存与接口耗时

基线为 `codex/bootstrap@7a7b49a`。发布库以 `(script_id, version)` 缓存已校验的发布记录、冻结的剧本和目录。第一次读取及封印变化时，依旧校验剧本与所有声明素材；同一进程中并发首次读只完整校验一次。普通读使用 `release.json` 的纳秒 mtime、大小、ctime 和文件身份检查缓存。检查拒绝目录链接和 Windows 重解析点。登记文件每次请求仍核查一次。

例如读取灯塔一张图时，存档服务先取得发布快照，使用其中的剧本执行角色和条件投影。确认有权读取后，沿同一快照检查该图的路径、大小和 SHA‑256。同版其他图片、语音在热路径无需读文件。发布库仍以受信任、只读的封存目录为前提。如果运维只修改某个资产而不更新发布记录，缓存不会主动发现未读取资产的变化。实际下载仍拒绝坏文件，显式审计、发布、进程重启及封印变化都会重新读全量字节。

目录与命令的定时日志通过 `uvicorn.error` 输出声明的路由模板和毫秒数，覆盖路由内的认证依赖、存档操作与响应模型构建。日志不包含请求路径参数、正文、查询参数或凭证。Compose 部署冒烟通过现有 HTTPS 反代首次读取目录，再严格检查热请求低于 200 ms，并打印容器开始到健康的耗时。

## 本机对照

Windows 回环 HTTP 的实际采样。改前取自独立的干净基线工作树，使用同一驱动和夹具。接口列出中位数和样本最大值，单位 ms。

| 项目 | 改前中位数 / 最大值 | 改后中位数 / 最大值 |
| --- | ---: | ---: |
| GET `/api/scripts`，热读 | 1,690.97 / 1,815.00 | 8.98 / 10.28 |
| POST `/api/saves` | 599.48 / 699.83 | 45.77 / 115.09 |
| POST `/api/saves/{id}/commands`，普通检查动作 | 641.34 / 703.25 | 50.25 / 81.39 |
| GET `/api/saves/{id}` | 315.60 / 364.28 | 18.32 / 22.24 |
| GET `/api/saves/{id}/media/old_tower` | 633.71 / 751.57 | 30.92 / 33.16 |

六个版本的热 `catalog()` 连续 100 次，从 162.92 秒到 0.796 秒。第一次目录查询分别为 1.44 秒和 1.87 秒，两边都要阅读并校验整个剧本和素材。Python 进程到就绪的单次样本分别为 3.16 秒和 2.63 秒。冷启动样本不足以判断提速，本机数据与生产环境报告的约 12 秒不可直接相比。实际 Compose 另包含 MongoDB、容器启动和健康探测。

前端 34 个测试文件共 577 项通过，TypeScript、Prettier 和生产构建通过。发布版热缓存、并发首读、文件变更、链接替换及目标素材完整性专项通过。Linux 完整 pytest 与部署冒烟记录在 GitHub PR 的 Checks。

## 复现

从 `backend` 执行 `uv run --locked python -m tests.publication_benchmark`。脚本生成 6 个隔离测试发布（两剧本各 1.0.0、1.1.0、1.2.0）并启动本机 FastAPI、SQLite 服务。HTTP 样本经回环连接，真实创建双人房间并提交普通检查命令。冷启动从 Python 子进程开始计至 `/health/ready`，不含发布夹具生成；目录首次读取另计。每个热接口各 15 次。媒体使用 70 字节合成 PNG。结果不含生产数据、生产负载、外部 AI 等待或实际网络往返。

## 代码阅读顺序

1. [发布库](../../backend/src/twoworlds/content/publication.py) 的 `release()`、`_record()` 和 `PublishedRelease.read_media()`。
2. [应用层](../../backend/src/twoworlds/application/saves.py) 的 `read_media()`，查看角色授权与同一快照如何衔接。
3. [路由定时](../../backend/src/twoworlds/api/routers/saves.py)、[端到端基准](../../backend/tests/publication_benchmark.py)和[部署冒烟断言](../../backend/tests/deployment_smoke.py)。
