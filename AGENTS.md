# 协作说明 · hex-aram-assistant（海斗助手）

给参与开发的 AI 智能体和协作者看：项目是什么、哪些线不能碰、怎么验证和发布、以前试过哪些路走不通。动手前先读这份、`README.md` 和 `docs/ROADMAP.md`。

## 1. 项目概览

- **定位**：英雄联盟国服「海克斯大乱斗」（ARAM: Mayhem，模式代号 `KIWI`，队列 `2400`）的 Windows 桌面助手，覆盖选人（换人、骰子）→ 选海克斯（三选一或四选一，档位、重随）→ 出装三个场景，结果直接叠加在客户端和游戏画面上。
- **使用者**：作者本人和朋友，非商用。统计数据来自 `czgreat/aramhex-data`（CC BY-NC 4.0）。
- **技术栈**：Python 3.11+、PySide6、requests、psutil、rapidfuzz、mss、Pillow、Windows OCR（pywinrt）、Velopack（自动更新）、PyInstaller。
- **平台**：只在 Windows 10/11 运行，但 `data/`、`game/`、`engine/`、`vision/matcher.py` 必须保持跨平台、不依赖 Qt，方便在 Linux CI 上测试。

## 2. 分层与模块边界

依赖只能从上往下：`app → ui → services → engine / vision / game / data / system → geometry、config、version`。`tests/test_architecture.py` 会检查引用方向、哪些层不能用 Qt，以及单个文件不超过 450 行。

| 目录（`src/hexaram/` 下） | 职责 | 约束 |
|---|---|---|
| `app/` | 入口：`gui` 桌面程序、`cli` 命令行、`selftest` 打包后的自检 | 只负责启动和拼装 |
| `ui/` | `window` 拼装；`modes` 两个模式各有哪些页面；`pages/` 一页一个文件，`widgets/` 自绘控件，两处都按模式分成 `aram/`（大乱斗）和 `tft/`（云顶），共用的放在外层；`shell/` 侧栏和英雄页头；`ingame/` 游戏内提示；`theme/` 外观 | 不直接联网、截屏、读客户端，都通过 `services` |
| `services/` | `controller` 一局游戏的进展；`game_watcher` 轮询；`auto_accept` 找到对局后倒数和自动接受；`scan_service` 识别；`scan_policy` 什么时候看、`card_tracker` 看到之后显示什么、`round_tracker` 现在是第几轮（都是纯规则）；`data_service`、`update_service` | 线程、定时器、Qt 信号都放这一层；后台线程只能通过信号回到主线程 |
| `engine/` | `stats` 收缩与区间、`augments` 英雄基线 Δ 与卡池过滤、`reroll` 重随期望、`champions` 换人与骰子、`items` 完整出装与命运之武器、`bands` 前 5% 与娱乐局对比、`tft` 云顶阵容排行、弈子带装、装备强度、`tft_augments` 云顶海克斯按给什么分组 | 纯 Python |
| `vision/` | `capture` 截屏、`cards` 找卡框定位置、`ink` 处理卡名图像和指纹、`ocr` 识别后端、`reader` 读一张卡名、`matcher` 卡名匹配、`scanner` 串起来、`debug` 存排查截图 | `matcher` 保持纯 Python |
| `game/` | `lcu/` 客户端、`live` 游戏内（127.0.0.1:2999）、`mode` 分清大乱斗和云顶、`tft_client` 云顶的独立客户端 | **只读 GET**，唯一的例外是 `LcuClient.accept_ready_check`（第 3 节第 1 条） |
| `data/` | 下载与校验（多镜像并发、SHA-256、`data-v<seq>`）、`bundled` 安装包自带数据、`freshness` 上次确认数据是最新的是什么时候、`Dataset`、图标地址规则 | 纯 Python + requests |
| `data/tft/` | 云顶：`source` 和 `tencent` 下载、解析国服资料，`model` 数据结构和查找；`stats` 统计数据的结构和解析，`stats_source` 下载和缓存；`local` 在自带的和缓存的里面挑新的 | 同上 |
| `system/` | `windows` 找窗口和防截屏、`process` 查进程、`hotkey`、`single_instance`、`updater`（Velopack） | Win32 API 只写在这里、`vision/ocr` 和 `ui/theme/titlebar`；不是 Windows 时要优雅降级 |
| `geometry`、`config`、`version` | 矩形、设置与默认值迁移、版本号 | 改设置默认值要递增 `PROFILE_VERSION` 并写迁移 |

其他目录：`packaging/` 打包和发布说明（改资源路径要同步）：`bundle_data.py`、`bundle_tft.py` 把两个模式的数据和图标放进安装包，`constraints.txt` 打包用的依赖版本，`check_delta.py` 试装增量包；`tools/render_ui.py` 把每个页面渲染成图片并检查放不下的文字；`tests/` 和源码同样分层；`.github/workflows/`：`ci.yml` 测试，`release.yml` 打包和发布，`ui-preview.yml` 界面预览。

## 3. 不能碰的线

1. **只读，唯一的例外是自动接受对局**：只用 LCU 和 Live Client 的只读接口及截屏。不读写游戏内存、不注入、不模拟键鼠、不自动选人或选海克斯。
   - 自动接受（`services/auto_accept.py`，设置 `auto_accept`）是作者 2026-12 同意加的。规则上是灰色的（见 README「合规说明」），所以这几条不要改：默认关闭，升级也不能替人打开；先倒数，屏幕上随时能取消；自己点过接受或拒绝的以自己点的为准；开关旁边写明账号风险。
   - 不要加随机延迟之类装成真人的做法，也不要在它前后接自动排队、自动选人：连起来就是挂机。
   - 发出去的只有 `/lol-matchmaking/v1/ready-check/accept` 这一个请求，`tests/test_architecture.py` 会检查。要加别的写操作，先问作者。
2. **不查别人**：没有作者明确同意，不做队友战绩查询；不保存其他玩家的身份信息；不批量抓取腾讯的非公开接口。
3. **数据协议**：aramhex-data 不可商用，分发时保留署名和协议文件（`packaging/bundle_data.py` 已处理）。
4. **云顶不做局内提示**：Riot 允许开局前就定好的固定推荐，不允许随局内情况变化的建议，也不能追踪对手；它的说法是「先自己打，打完再分析」。所以局中只能读屏记下自己选过的海克斯（`tft_record`，默认关闭），打完在「对局」页看。局中不要加悬浮面板、强度提示或「现在该拿什么」，不要读对手的盘面。
5. **仓库是公开的**：不提交版权图片（作者头像只在本机设置里选；英雄头像、海克斯和装备图标只在打包时下载进安装包；带官方图标的截图也不提交）、密钥和个人信息。
6. **网络**：使用者在国内，GitHub 经常连不上。任何联网都必须在后台线程、有短的连接超时，并且不能阻塞读客户端和截屏识别（`services/workers.py` 里联网、读客户端、截屏识别是三个独立线程池）。
7. **能不联网就不联网**：两个模式的数据和图标都在安装包里，跟着版本一起更新。平时只有每天查一次新版本；数据一周没确认过、又没有新版本时才单独去查（`Controller._refresh_data`、`data/freshness.py`），安装包里没有的图标用到才下。不要加每次启动都发的请求，设置里的手动更新随时可以。

## 4. 数据与统计口径

- **数据目录**：`meta.json`、`augments.json`、`heroes.json`、`hero_augments.json` 必需；`core_builds.json`、`hero_augment_items.json`、`item_metadata.json`、`bands/<casual|mid|high>/` 可选。
- **海克斯评分**：以英雄胜率为基线，在 logit 空间估计每个海克斯跨英雄的平均效应作为先验，再做 Beta-Binomial 收缩，`Δ = 收缩胜率 − 英雄基线`。卡池阈值以下的稀疏组合不参与排名和重随期望。档位 S ≥ 3.5、A ≥ 1.5、B ≥ 0、C ≥ −3.5（百分点）。
- **分段对比**（`engine/bands.py`）：`Δ前5% − Δ娱乐局`，只显示两边各 ≥ 300 局、差值 ≥ 随机波动 3 倍、且 ≥ 2 个百分点的组合（16.24 约占 4%）。阈值放松会把大量运气当成规律。
- **轮次和稀有度**（`engine/rounds.py`、`services/round_tracker.py`）：一局选四次（3、7、11、15 级）。哪几轮会出、各轮稀有度概率、稀有度差距都写在 `rounds.py`，新版本出了新海克斯要重新核对，没列出的当作四轮都会出。正常一轮里十个人稀有度相同，所以**不同稀有度的胜率不能直接比**，几张卡稀有度混着时先折算。现在是第几轮靠数选卡界面，用等级封顶、用屏幕上的卡校正。
- **识别流程**（`vision/scanner.py`）：
  - 选卡界面的位置是固定的：1080p 下卡宽 320、中心距 368、顶边 192、卡名中线 445，整排居中，随窗口高度缩放；三张和四张都有可能。平时只截卡名那一条（1440×36），看有没有成对的亮卡框，不到 1 毫秒，没有卡框就不读字。聊天框、商店、技能说明里也有海克斯名字，没有卡框所以不会误认。
  - 每张卡的名字单独截、单独读。整张画面丢给 Windows OCR 时两个字的名字（大力、捐赠）经常被跳过；单独截出来要放大、去背景（`ink.VARIANTS`），一种读不准换下一种。用指纹判断有没有变，只重读变了的那张。
  - 什么时候看（`services/scan_policy.py`）：整局都看，阵亡、开局、正在选时每 0.1 秒，其余 0.3 秒。显示什么（`services/card_tracker.py`）：全部认出来才推荐，有一张正在换就等，不拿剩下的凑合。
  - 同一次的几张卡稀有度可以不同（有的城邦会这样），重随也可能换稀有度，不要按稀有度过滤或纠正识别结果。
  - 没认出来的截图存在用户目录的 `scan-debug/`，校准位置以真实截图为准。截图里有别的玩家的名字，**不要提交到仓库或发到网上**，测试用 `tests/vision/screens.py` 现画的界面。
  - 改了 `vision/` 后把分支命名为 `feat/scan…` 推送，`识别检查` 会在 Windows 上用真的 OCR 测一遍 238 个名字。
- **完整出装**（`engine/items.py`）：`hero_items.json` 是对局结束时持有某件传说装备的局数，胜率只和本英雄其他成装比（向成装平均收缩），候选至少 3% 的对局做过；鞋从 `hero_item_holdings.json` 里挑，按最常做的排。对面伤害类型按对面英雄常做的法强装和物理输出装的局数比例估算，≥ 60% 偏法术、≤ 40% 偏物理时才把本英雄常做的对应防装提前。
- **全部是相关关系**：海克斯按对局结束时持有统计，任务型和后期海克斯受对局时长影响；装备统计也有同样的偏差。文字里不要编因果解释。
- **云顶资料**（`data/tft/`）：弈子、羁绊、装备、海克斯（强化符文），来自国服官网资料站公开的静态文件，打包时放进安装包，不提交到仓库。
  - 同一个弈子在不同来源里编号写法不同（`DA_Ahri19` / `DA_19_Ahri`），查找一律用 `Catalog.unit()` 这类方法，不要直接拿编号当字典键。
  - 海克斯的名字官网有时比游戏慢几天（游戏里已经是「Drop」，官网还写「节拍」），读屏会认不出来，所以再按编号对照 Riot 公开的静态资料（Data Dragon），不一样的记在 `Augment.aka`，识别和搜索两个都认（`data/tft/game_names.py`）。显示只用官网的：2026-12-23 两份差 4 个，哪份对说不准。
  - 国服官方推荐阵容 v0.15 按作者要求去掉了，不要再加回来。
  - 官网的胜率阵容用的是没有公开的内部接口（`mlol.qt.qq.com`），按第 3 节第 2 条不用。
  - 文件格式变了时 `sync` 会报错并保留旧资料；推送到 `feat/tft…` 分支，`云顶资料检查` 会用真实文件测一遍。
- **云顶统计**（`data/tft/stats*.py`、`engine/tft.py`）：
  - 只有 tftstats 一个来源，仓库主人和作者沟通过，同意放进软件里（2026-12）。打包时从 `carsonhu/tftstats-site` 仓库取，只带最新版本、三服合计的，大师以上、宗师以上、王者各一份；程序单独更新时读它的网站，先看 `meta.json`，没更新就不下载。不提交到本仓库、不另外转存，测试里用编的数字。界面、安装包里的 `DATA.txt` 和文档都要注明来源。
  - 用 Riot 接口自己采集的程序在 `feat/tft-data` 分支，没有合并：个人密钥不能用于公开发布的程序，要先拿到正式密钥。它和 tftstats 是**同一批高分段对局，绝不能相加**。
  - 阵容按弈子构成分，不看星级、等级、名次，否则「凑成了的」会自成一组，名次虚高。装备只和同一弈子常做的（≥ 5%）同类装备比：少见的装备多半是后期顺手挂的，名次好看不代表强。
  - 装备强度（`rank_items`）在每个弈子身上比「带这件」和「带其他同类装备」，再按局数加权合起来，减掉运气造成的差异后收缩。不要直接按平均名次排：肉装总是前排带、输出装总是主 C 带。档位 S ≥ +0.15 名、A ≥ +0.07、B ≥ −0.03、C ≥ −0.10。冠冕多一个人口，和纹章放一组。
  - 海克斯没有强度数据：Riot 接口里没有，tftstats 也没有。页面上的分组（`engine/tft_augments.py`）只看效果文字里先提到什么，会有分得不准的，不要当成资料用。DataTFT 的评级要先谈授权，别的仓库里从它那里抓来的也不能用。MetaBot.gg 允许注明来源后使用它公开接口（metabot.gg/en/ai）返回的数据，但接口里没有海克斯（2026-12-23 试过：云顶只有阵容、弈子、羁绊、装备，按名字查四个海克斯都查不到）；它网页上的评级不能抓，要用得先问。现在只放一个去它那里的链接。
  - 段位（`stats.RANKS`，侧栏里选）：大师以上含同一局里的全部玩家，平均第 4.49 名；宗师以上、王者只算这些玩家自己的盘面，平均第 4.20、4.05 名（19.2）。所以阵容档位和**同段位的平均**比：S 好 0.20 名以上、A 好 0.05、B 差 0.10 以内、C 差 0.35 以内；不同段位的名次不能直接比，也不能相加（低档包含高档）。
- **云顶客户端和自己的对局**（`game/tft_client.py`、`services/tft_recorder.py`、`services/tft_choices.py`、`vision/tft.py`、`data/tft/journal.py`、`engine/tft_review.py`）：
  - 国服云顶 2026-11 起是独立客户端，英雄联盟客户端里看不到云顶的房间，游戏内的 2999 接口也没有了。它自己带一份 LCU，端口和令牌在 `TFTTencentClient.exe` 的启动参数里（`LeagueClientPort`、`LeagueClientAuthToken`）。真正的游戏进程 `TFTTencentClient-Win64-Shipping.exe` 受反作弊保护：只看名字，不要打开它；读启动参数用 `system/process.py`，不要换成 psutil 的 `cmdline()`（会先试着读对方内存）。
  - 用到的接口只有两个，都只查登录的账号自己：`/lol-summoner/v1/current-summoner`、`/lol-match-history/v1/products/tft/<自己的 puuid>/matches`。战绩里有同局其他人，解析时直接丢掉，不存。
  - 客户端还会写 `%LOCALAPPDATA%\TFT\Saved\Logs\TFTEoGStats.json`，对局中每几十秒更新一次，有八个人的血量和盘面。那是对手的实时信息，不要用；里面的海克斯一直是空的，用了也没好处。
  - 海克斯在战绩、本地文件、日志里都没有（14.23 起 Riot 去掉了），只能读屏。选了哪张画面上看不出来，按卡消失前鼠标在哪张卡上猜，界面上标「猜的」，可以改。
  - 名字只差罗马数字的（「盲盒 I / II / III」）必须一字不差才认，少读了数字就当没认出来：记错比没记更糟。「拥抱」和「拥抱 II」这种，数字没读到时会认成前一个（2,160 次里出现过 1 次）。
  - 位置照国服 S19 真机截图量的（`vision/tft.py` 开头的常量），只见过棱彩的卡框，白银、黄金的还没核对。改了以后把分支命名为 `feat/tft-screen…` 推送，`识别检查` 会在 Windows 上把全部名字认一遍。
  - 个人对局太少，海克斯名次按 60 局往自己的平均收缩，不到 20 局的明说看不出好坏，不要给档位。
- **改算法前**先看 `tests/engine/` 下的测试，保证阈值和不变量不被破坏。

## 5. 以前试过、没有合并的方向

`gemini-test` 分支（2026-12）做过下面几件事，评估后没有进主线，除非数据源变了，不要重复：

- **海克斯 × 装备联动**：`hero_augment_items.json` 只有命运之武器一张海克斯，每个英雄最多三件已经挑过的推荐装；拿它和三件套路线的胜率比较，两组口径不同（出满三件的对局胜率天然偏高），会给出「胜率更高却建议避开」的矛盾结论。
- **三件套流派重排**：加分规则是手写关键词和拍脑袋的系数，不是从数据里算的；装备名单写死，版本一变就失效。
- **CommunityDragon 海克斯描述**：`cherry-augments.json` 里海克斯编号和我们的数据对得上（例如 1001 泰坦的坚决），但 `summaryDescription` 全是空的；`cdragon/arena/*.json` 有描述，但只有斗魂竞技场的海克斯。

## 6. 开发与测试

```bash
pip install -e ".[gui,dev]"
QT_QPA_PLATFORM=offscreen pytest                     # 全部测试（界面测试用无窗口模式）
HEXARAM_REAL_DATA=/path/to/aramhex-data pytest      # 加上真实数据的回归检查

hexaram champs --top 20
hexaram augments 亚索 --rarity gold                  # 含分段对比
hexaram pick 亚索 鼓声暴起低音轰鸣 暴击律动 神圣干预
hexaram ocr-test 截图.png --crop
hexaram tft update                                   # 云顶资料：下载、查询
hexaram tft show 阿狸
hexaram tft comps                                    # 云顶阵容排行；items 全部装备强度，items 阿狸 看他带什么
```

- 改界面后运行 `python tools/render_ui.py <aramhex-data> <输出目录>`，两套外观、最小窗口（`--width 1080 --height 640`）都看一遍，「放不下的文字」要是 0 处。推送到 `feat/ui*` 分支会在 Windows 上用真实字体和官方图标再跑一次（`ui-preview.yml`）。
- `docs/` 里的截图对应 README，用不带 `--icons` 的渲染结果，界面有明显变化时一起更新。
- 测试不要访问真实网络：控制器测试里关掉 `auto_update_data` 和 `auto_update_app`，或者注入假的 HTTP 会话。

### 界面约定

- 两个模式同一套版式，新页面照着来（`pages/base.py` 的 `add_head`、`add_note`，云顶的页面继承 `pages/tft/common.py` 的 `TftPage`）：最上面左边一句结论、右边搜索；中间是内容；数据口径和来源放在最后。分组的列表左边留一栏写这一组是什么（英雄墙的胜率段、弈子墙的费用、阵容和装备的档位、设置的组名），右边是内容。
- 列名只在列表最上面写一次（`widgets/tft/table.py` 的 `Columns` 和 `ColumnNames`），不要每行重复；列名和数字用同一个 `Columns` 算位置，窗口窄时一起省掉标了 `optional` 的列。
- 装备的一行两边共用 `widgets/gear.py`：左边图标和名字，右边是多少人做、好多少。
- 云顶每个赛季换皮肤，光看头像认不出来：弈子墙和阵容详情的头像上要写名字，列表里的小头像靠悬停提示。
- 海克斯图标（两个模式都是）是浅色线条，要放在深色底上（`HexIcon` 的 `rarity:`）。
- 正在下载、没下载下来、搜不到时，用 `Verdict.set_placeholder` 写清楚现在是什么情况、可以怎么做，不要停在「正在读取」。
- 颜色只从 `theme.color()` 取，深浅两套配色都在 `theme.py`，正文对比度不低于 4.5（有测试）。麦秆黄只表示「推荐」，绿 / 红只表示胜率变高 / 变低，强调色只用在当前位置和按钮。
- 叠在客户端和游戏画面上的面板用 `theme.hud()`，始终深色。
- 控件里不要用 `setFont` 配合切换 `role` 再重新应用样式表，字体会被还原；会变字号的文字把字体写进控件自己的样式表（见 `Verdict.recolor`）。
- 界面文字写给玩家看：不出现公式、E[X]、「阈值」「初始化」这类词。

## 7. 版本与发布

- 版本号 `主.次.数据期数`，例如 `0.6.28`；tag 为 `v0.6.28`。`pyproject.toml` 的 `version` 和 `src/hexaram/__init__.py` 的 `__version__` 只写到「主.次.0」，期数由 CI 填。
- **代码有改动就要升「次」版本号**：同一个「主.次」配同一期数据的 tag 已存在时，CI 会跳过发布。
- 推送到 `main` 触发发布；每天定时检查新数据，有新一期就自动发 `v主.次.新期数`。
- 发布用 Velopack：CI 先下载上一个版本，生成增量包（只改代码的几百 KB，带新数据的一两 MB），用上一版的更新程序试装一遍（`packaging/check_delta.py`），再上传安装版 `Setup.exe`、免安装版 `Portable.zip`、完整包和增量包。**不要删除最新的几个 Release**，已安装的用户靠它们增量更新。
- 改了打包、更新或者依赖版本，先推送到 `refactor/` 开头的分支：照正式发布的步骤打包、自检、生成并试装增量包，但不发布，增量包不能用就报错。
- **增量包为什么会没有**：vpk 1.2 自带的 zstd 打不开中文名的文件，这种文件一变，整个增量包就生成不出来，CI 只能退回发完整包（50 多 MB）。0.15 和 0.16 的几个版本就是这样断的。
  - 安装包里的文件名只能用英文，`build_windows.ps1` 会检查。以前的 `数据说明.txt` 每次换数据都变，已改名 `DATA.txt`。
  - 唯一改不掉的是 vpk 用软件名生成的「海斗助手_ExecutionStub.exe」，它跟着程序图标和 vpk 的版本变。所以图标用提交在仓库里的 `packaging/app.ico`，打包时不重新画：同样的代码在不同机器上画出来会差十几个像素。它要和上一个已发布版本的一个字节不差，不一致时从那一版的完整包里取出 `setup.ico` 换上。换图标（`ICON_PALETTE`、`app_icon`，改完运行 `packaging/make_icon.py`）或者升级 vpk，那一版就没有增量包，非改不可时要知道这个代价。上游在 1.2.161 之后修好了（velopack 提交 8d2844f），等有正式版再升。
  - 断一次影响不止一版：没跟上那一版的人，之后第一次更新都要下完整包。Velopack 会先试增量包、装不上再下完整包，`AppUpdater.download` 把后面这步换成断点续传。
  - 打包用的依赖版本固定在 `packaging/constraints.txt`，隔几个月攒着升一次：Qt 一变，增量包会大十几 MB。
- Velopack 的请求默认没有超时，国内会永远卡在「正在检查」：检查和下载都要经过 `system/updater.run_limited`，并且先查 GitHub 接口、再查 `releases/latest/download`。连不上要报失败，不能显示「已是最新」。`tests/system/test_updater.py` 用真正的 Velopack 库和本机服务器覆盖了这些情况。
- 打包时下不到的图标和云顶资料，用上一个版本安装包里的；加起来还缺一成以上才中止，多半是 CommunityDragon 或腾讯暂时连不上，重新运行即可。
- 每次发布要同时更新 `packaging/RELEASE_NOTES.md` 的「这一版的变化」。
- 只整理代码、使用者看不出变化时可以不升版本号：推送后 CI 会跳过发布，改动跟着下一期数据一起发出去。
- 当前会话不能删除 Release 和 tag，需要时请作者在 GitHub 网页上操作。
- 免安装版（Portable.zip）里没有完整包，第一次更新只能下完整包；`updater.prefetch_full_package` 负责断点续传，Velopack 看到 packages 目录里已有完整包就直接用。程序只能开一个（`system/single_instance.py`），退出时 `os._exit`，避免后台线程拖住进程导致 Velopack 迟迟不能安装。排查更新问题先让作者点「复制更新日志」。

## 8. 多智能体协作

1. **分支隔离**：实验性改动不要直接进 `main`，用 `feat/<主题>`、`fix/<问题>` 或 `<智能体>-test` 分支。
2. **先读后改，改动要小**：先确认现状和设计意图，不重复造轮子，不破坏已有抽象。
3. **每次改动跑测试**：至少跑受影响的模块和全部无界面测试；只能在真实 Windows 客户端验证的部分要写明。
4. **风格**：注释、文档、提交信息用简体中文，说明为什么改；类型注解完整（`from __future__ import annotations`），不可变数据用 `dataclass(frozen=True)`。
5. **交接**：注明分支名、改了什么、跑过哪些验证和结果、还剩什么没做。
