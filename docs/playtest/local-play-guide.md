# Windows 本机双人试玩指南

两名玩家共用一台 Windows 电脑，各用一个浏览器和一个本地账号。试玩版《末班星轨》1.2.0 从站台、列车第一次联系开始，到双方安装导轨为止。页面顶端应显示 **本地试玩版 · 合成占位素材 · 非正式发布内容**。想保留解谜体验，可以由观察者保管下方的通关顺序。

## 打开游戏

1. 安装 Git for Windows、uv 和 Docker Desktop。通过 Windows 开始菜单打开 Docker Desktop，选择 Linux 容器，等引擎显示 Running。首次安装若提示启用 WSL 2 或重启，请完成后再打开 PowerShell。
2. 在 PowerShell 执行以下命令。能够看到 Docker 客户端和服务器版本、Compose 版本和 uv 版本后继续。

   ```powershell
   git --version
   uv --version
   docker version
   docker compose version
   ```

3. 首次获取项目。在本阶段 PR 合并前使用下面的试玩分支。合并后可把分支名换成 `codex/bootstrap`。已有仓库且保留本地修改时，用另一个目录克隆。

   ```powershell
   git clone -b codex/t17-3-5-5-starline-s03-local-playtest https://github.com/ajsjsjjbshshsj/two-worlds-agent-game.git tw-local-s03
   cd tw-local-s03
   uv python install 3.12
   uv run --project backend --locked python -m twoworlds.demo_content .local-demo-content
   docker compose -f compose.demo.yml up -d --build
   docker compose -f compose.demo.yml ps
   ```

   首次构建需要联网下载依赖。生成器应列出 Lighthouse 1.0.0（28 项）、Starline 1.0.0 和 1.2.0（各 25 项）。已有旧包时，在仓库根目录先运行 `docker compose -f compose.demo.yml down`，确认目录只放本地生成内容，然后在生成命令末尾加 `--force`，再启动。此操作保留 SQLite 卷。
4. Chrome 普通窗口作为 A，Edge 普通窗口或 Chrome 无痕窗口作为 B。两个普通 Chrome 标签页会共享账号。两边都打开 <http://127.0.0.1:8080>。请保持同一地址；前后端端口 8080 和 8000 只绑定本机回环。

## 注册和碰面

1. 两边分别点“立即注册”，填写不同的测试邮箱，例如 `station@example.com` 和 `train@example.com`、各自的显示名称和密码，再点“发送验证码”。
2. 在项目目录的 PowerShell 执行 `docker compose -f compose.demo.yml logs -f backend`。找到与自己的邮箱、`purpose=register` 匹配的最新六位数，填回网页，点“注册并登录”。本地 Demo 将验证码打印在这里。Ctrl+C 结束查看日志，游戏继续运行。请勿分享日志、邀请链接或密码。
3. A 点“创建新房间”，复制页面生成的邀请链接并停留在房间页。B 在独立浏览器打开它，登录或从“进入我的房间”点“确认以当前身份加入 · 角色 B”。A 的前台房间页会自动检查，两边应显示“双方已就位”。需要时仍可手动刷新。
4. A 先点“进入剧本书架”，在《末班星轨》**内容版本 1.2.0** 的卡片点“开始这段故事”。B 再进书架（已经打开就点“刷新书架”），点“继续原存档”。双方游戏页应分别显示角色 A/B、内容 1.2.0、进度 0。每个房间同一剧本只有一个版本；想玩另一个版本，用同一对账号新建房间。1.0.0 仍可按原玩法到结局。

## 从回声走到导轨

“我能做什么”中的下拉框会保留英文参数，选择后还要点“确认”。两人轮流操作，等两边的进度更新，再进行下一步。以下为从新档开始、不试错的路径。

| 顺序 | 谁在哪里做什么 | 两人如何确认 |
| --- | --- | --- |
| 1–2 | A、B 各自点“确认 检查物件”。A 看站台检修记录，B 看列车功率板。 | 在各自“我的私人线索”里读到自己的记录，口头交流需要调整的设备。 |
| 3 | A 在“调整回声闸”选 `position=east` 并确认。 | A 的“把回声送出去”出现可操作的挡片。 |
| 4 | B 在“分配设备能源”选 `sonar=true`、`engine=false`、`lamp=false` 并确认。 | 声呐有供电，B 能观察挡片调整前后的轮廓。 |
| 5–6 | A 点“朝候车厅展开”；B 看到“轨道窄峰”后点“采集回声轮廓”。 | 两边出现“轨道回声已复核”。刷新仍能看到。 |
| 7–8 | A 根据自己的维修图点“主桥标钉”。B 在“断轨定位”点“开启测量批次”。 | B 看到当前批次标识；A 能看见进度，但看不到 B 的候选轨段。 |
| 9–10 | B 先点“近端锚点”，再点“桥侧锚点”。 | B 分别看到近端、远端候选，两份只在一处重合。也可先近测，等 A 首次标记再远测。 |
| 11–12 | B 点“复核双参照”，成功后点“发布施工位置”。 | 双方此时才看见“施工位置 · bridge_2”。 |
| 13 | A 点“安装已发布导轨”。 | 两边显示 `boarding` 和“导轨已安装，回声闸已锁定”。到这里本次试玩结束，可返回书架。 |

## 试错和恢复

- A 点“候车窗反光点”或 B 点“近端反光”，页面会说明失败原因，进度不变。直接改用适合的标钉或取景。
- B 未取近测，或 A 尚未标记时，B 没有远测按钮。近测已保存时，等 A 首次标记即可继续。
- B 选“远端边缘”可能在复核时发现没有交集。“重开测量批次”后核对新批次标识，重新取近、远样本。同代 A 标记保留。
- 尚未发布时，改闸位再改回会清除临时批次和标记。恢复东闸、正确挡片和供电，再标记、开批即可。S02 复核和已发布的施工位置保留。
- 已收到成功反馈后，两边可分别按 F5。重启测试用 `docker compose -f compose.demo.yml restart backend`。等连接恢复，核对双方场景、进度和自己的线索。若仍未同步，点“重新读取 / 获取搭档进度”。结果未知时，先在原页面核对原请求，特别是标记和复核等结构化操作；刷新会失去本页尚未确认的请求编号。
- 如打不开网页，检查 Docker Desktop、当前目录、`docker compose -f compose.demo.yml ps` 和端口占用。书架没有 1.2.0 时先核对生成器输出，再确认是否在已绑定旧版的房间。遇到隐私串号、存档丢失或持续不同步时暂停，并填写[试玩记录表](starline-s03-playtest-checklist.md)。

## 内部候选场景底图

Docker 里的默认页面不包含未签核的四张场景底图，地址参数也不能打开它们。内部预览要另起一个开发服务器，并只在受控环境使用：

```powershell
cd frontend
$env:VITE_SCENE_CANDIDATES = '1'
node .\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5207 --strictPort
```

页面会标明「内部候选美术 · 尚未签核」。这个开关是构建配置，不是登录凭证，不能带到正式公网。

## 停止与清理

在项目根目录运行 `docker compose -f compose.demo.yml down`，下次按相同目录和 Compose 文件启动即可恢复。若明确要永久删除本项目 Demo 的全部账号、房间和进度，使用 `docker compose -f compose.demo.yml down -v`。这是清空试玩库，不是重启步骤。需要同时移除合成素材时，先核对当前目录及 `.local-demo-content/manifest.json` 的本地 Demo 标记，再执行 `Remove-Item -LiteralPath .local-demo-content -Recurse -Force`。关闭无痕窗口，或在浏览器设置中清除此本机地址的站点数据。
