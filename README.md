# 大富翁 Monopoly（本地 / 局域网 / 公网联机网页版）

一个零第三方依赖、无需构建步骤的 Monopoly 完整对局应用：Python 标准库规则引擎与 HTTP/SSE 服务 + 原生 HTML/CSS/ES Modules 网页端，支持桌面、iPad 与手机扫码跨网联机。

## 更新说明（V2.2）

上次四人局之后，针对大家遇到的滚雪球太快、凑人不方便和手机端显示问题，更新了以下内容：

**1. 新增功能**

* **城市股市（可选房规）**：新增交通、能源、地产、科技金融、黄金国债 5 只股票，价格随全图建房和世界事件波动；每 5 轮统一发一次分红，缺钱交租时可以 95 折随时卖股救急。同一轮抢买的人太多会自动加价并压低涨幅，防止无脑套利。
* **AI 对手**：开局时可以把任意位置设为「休闲 AI」或「进阶 AI」，人不够时可以直接补位，一个人也能开局。
* **房间聊天与表情**：新增文字聊天室，互动表情扩充到 16 个；开局改为掷骰比点数决定先后手。

**2. 规则平衡调整**

* **破产归无主**：玩家破产后，名下地产不再直接送给债主，而是回归无主地，债主改为领一笔银行清算补偿，减少一家独大。
* **富人税重做**：改为按总净资产收税，不再出现资产第一却因为现金少几乎不交税的情况。
* **起点奖励微调**：精准落起点由 $400 降为 $300；新增「排名动态平衡」、稀有「挖出油田」事件以及主动拍卖手里空地的功能。

**3. 体验与修复**

* 交易时棋盘会直接高亮双方涉及的地块，手机端也可以边谈交易边看棋盘。
* 修复了手机端棋盘裁切、弹窗遮挡以及几个偶发卡死的小 Bug。

网页端刷新 [https://monopoly-jlfq.onrender.com](https://monopoly-jlfq.onrender.com) 即可直接玩到最新版。

## 核心特性

* **40 格标准棋盘 + 3 套主题地图**：

  * 🇺🇸 **美国经典**（Atlantic City 经典街区）
  * 🇨🇳 **中国神州纵横**（按 8 大城市群/核心商圈梯度排布：华中烟火 → 滨海度假 → 西部三城 → 长三角 → 粤港澳 → 北京 → 上海 → 香港地王，配四大高铁干线与国家电网/中国水务）
  * 🇪🇺 **欧洲名城巡礼**（中东欧 → 南欧 → 意大利 → 德奥 → 荷比卢 → 北欧 → 英法瑞 → 日内瓦/摩纳哥，配欧洲四大传奇列车与清洁能源）
  * 机会卡定点移动格会根据当前所选地图动态显示真实地名。
* **3 档规则模式**：简化版（`simple`）、标准核心（`standard`）、完整版（`full`，含 32 房/12 酒店银行限量、10% 赎回/过户利息，以及银行缺房时酒店直接降级拆卖变现）。
* **4 项可选房规 + 世界特殊事件系统（可选）**：

  * 房规：流拍拍卖、免费停车奖池、停在起点双倍领薪、快速开局随机发地。
  * **世界大事件（带 1 回合新闻预警 + 3 档频率）**：开局可选 `关闭 / 温和 / 标准 / 动荡`，前 3 轮保护期，含 10 个通用事件（金融危机、反垄断审查、富人税与消费券、租客保护令、局部地震、暴风雪封路、世博会热点区、建材大甩卖、政策救市、银行法拍日）与 3 套地图各 2 个专属彩蛋。
* **完整交易与博弈**：支持现金 + 地产 + 出狱卡交易、筹款阶段紧急自救交易、接收方一键**修改还价（Counter-offer）**、交易界面明确标注已抵押地产，完整模式收取 10% 抵押过户费。
* **多人联机与实时同步**：支持本机热座、局域网扫码联机与 Cloudflare Quick Tunnel 一键公网联机；支持座位认领/释放、房主权限保护、SSE 实时推送（断线自动降级长轮询）、回合限时倒计时与服务端超时托管（含筹款阶段自动清算）、表情弹幕。
* **4 槽位手动存档与导入导出**：支持 4 个命名存档槽位与 JSON 文件导出/导入，完整保留对局状态、世界事件进度、事件历史与 RNG 随机序列。
* **三语界面与体验细节**：中 / English / Русский 三语完整覆盖；暗色模式、Web Audio 合成音效、棋子跳步动画、终局净资产折线图、移动端抽屉底栏与棋盘双指缩放；桌面端支持 `Space` 掷骰、`Enter` 主操作确认、`Esc` 关闭弹窗。

## 运行方式

环境要求：Python 3.10 或更高版本（仅标准库，无需安装依赖）。

```bash
python server.py                  # 本机游玩 (http://127.0.0.1:8765)
python server.py --lan            # 局域网联机（同 Wi-Fi 手机扫码加入）
python server.py --lan --public   # 公网联机（自动拉起 Cloudflare Quick Tunnel）
python server.py --cloud          # 云端多房间模式（4 位数字房间号 + 手机直接当房主）
```

### ☁️ 免费云端部署到 Render（免绑卡、免电脑、手机直接开房）

> 注：Hugging Face Spaces 现已收紧免费额度（免费个人账号不再开放 CPU Basic / Docker，仅剩 Static 与受限的 ZeroGPU）。**Render Free** 仍支持真正免费、**无需绑定信用卡**的 Python Web 服务，自带 HTTPS（闲置 15 分钟休眠，打开时前端会自动显示唤醒动画并重试）。

1. 将本项目推送到你的 GitHub 仓库（确保包含 `server.py`、`render.yaml`、`requirements.txt`、`monopoly/`、`web/`，**不要上传** `cloudflared.exe` 和 `saves/`）；
2. 登录 [Render](https://render.com) → 点击 **New +** → **Web Service** → 连接你的 GitHub 仓库；
3. 按以下配置（若选择 **Blueprint** 则自动读取根目录 `render.yaml`）：
   - **Runtime**：`Python 3`
   - **Build Command**：留空
   - **Start Command**：`python -u server.py --cloud`
   - **Instance Type**：`Free`
   - **Environment Variable**：`MONOPOLY_CLOUD=1`
4. 点击 **Create Web Service**，等待约 1 分钟部署完成后，手机打开分配的 `https://xxx.onrender.com` 即可直接点「🎲 创建新房间」，生成 4 位数字房间号与邀请链接/二维码发给朋友开玩！

> 备选：如果不想绑定 GitHub，也可以在 Render 之外使用任意支持 Python 的免费/轻量主机（直接执行 `python -u server.py --cloud --port <端口>`）。

Windows / macOS 用户也可直接双击根目录的一键启动脚本：

* `启动大富翁\_本机游玩.bat`
* `启动大富翁\_局域网联机.bat` / `.command`
* `启动大富翁\_公网联机\_Cloudflare.bat` / `.command`

常用参数：

```bash
python server.py --port 9000                 # 指定端口
python server.py --host 0.0.0.0              # 自定义监听地址
python server.py --save path/to/save.json    # 指定存档目录基准路径
python server.py --no-browser                # 不自动打开浏览器
python server.py --verbose                   # 输出 HTTP 请求日志
```

运行全部单元测试：

```bash
python -m unittest discover -s tests
```

## HTTP API 概览

|方法|路径|说明|
|-|-|-|
|GET|`/api/state`|当前对局状态、事件、座位与可用操作（支持 `since`/`seq`/`game\_id`/`wait` 长轮询）|
|GET|`/api/events`|SSE 实时推送流（状态更新与表情弹幕）|
|GET|`/api/meta`|棋盘、卡牌、模式、世界事件等静态元数据|
|GET|`/api/lan-info`|局域网 / 公网联机地址、隧道状态与座位信息|
|POST|`/api/new-game`|新开对局（房主限定），支持 `mode`、`theme`、`houseRules`、`turnTimer`、`worldEvents`|
|POST|`/api/action`|执行引擎动作（带 `state\_version` 乐观锁与座位鉴权）|
|POST|`/api/seat/claim` / `/api/seat/release`|联机认领或释放玩家座位|
|POST|`/api/emote`|发送实时表情弹幕|
|GET / POST|`/api/slots` · `/api/slots/{save,load,delete}`|4 槽位存档管理（写操作房主限定）|
|GET / POST|`/api/save` · `/api/import`|导出 / 导入完整 JSON 存档|

## 目录结构

```
monopoly/
├── DESIGN.md                  # 架构设计与规则决议记录
├── README.md                  # 本说明文档
├── server.py                  # HTTP/SSE 服务、联机座位、超时托管、多槽存档与隧道管理
├── monopoly/
│   ├── board.py               # 40 格棋盘与基础数值
│   ├── cards.py               # 32 张机会 / 社区福利卡定义
│   ├── world_events.py        # 17 个世界大事件定义与 3 档频率配置
│   ├── stocks.py              # 城市股市（5 只行业/避险股票、季报分红与防套利定价）
│   ├── ai.py                  # 自博弈训练 AI 对手（休闲 / 进阶两档）
│   ├── models.py              # Player / PropertyState 数据模型
│   ├── engine.py              # 核心状态机（掷骰、建筑、交易、拍卖、破产、世界事件、股市）
│   └── save.py                # 原子存档读写与 Schema 校验
├── web/
│   ├── index.html             # 应用外壳（ESM 入口）
│   ├── style.css              # 亮/暗双主题与桌面/平板/手机响应式样式
│   ├── i18n.json              # 中/英/俄三语字典（含 3 套地图、17 个世界事件与股市文案）
│   ├── app.js                 # 前端 ES Module 主入口与快捷键绑定
│   ├── js/                    # 模块化前端源码（state/audio/svg/qr/i18n/network/effects/board/panels/modals/setup）
│   └── assets/                # 品牌与视觉资源
├── tests/                     # unittest 测试套件（引擎、规则、世界事件、i18n、HTTP/SSE/联机）
└── saves/                     # 运行时存档槽位目录
```

> 详细规则演进与设计决议见 \[DESIGN.md](DESIGN.md)。

