# 协作说明 · Grandmaster（原名海斗助手）

给参与开发的 AI 智能体和协作者看：项目是什么、哪些线不能碰、动手前看哪份、怎么验证和发布、几个对话怎么一起改。这份每次都要看；各模块细则在 `docs/dev/` 里，改到哪里看哪份（第 4 节）。

## 1. 项目概览

- **定位**：英雄联盟国服「海克斯大乱斗」（ARAM: Mayhem，模式代号 `KIWI`，队列 `2400`）的 Windows 桌面助手，覆盖选人（换人、骰子）→ 选海克斯（三选一或四选一，档位、重随）→ 出装三个场景，结果直接叠加在客户端和游戏画面上。
- **使用者**：作者本人和朋友，非商用。统计数据来自 `czgreat/aramhex-data`（CC BY-NC 4.0）。
- **技术栈**：Python 3.11+、PySide6、requests、psutil、rapidfuzz、mss、Pillow、Windows OCR（pywinrt）、Velopack（自动更新）、PyInstaller。
- **平台**：只在 Windows 10/11 运行，但 `data/`、`game/`、`engine/`、`vision/matcher.py` 必须保持跨平台、不依赖 Qt，方便在 Linux CI 上测试。

## 2. 分层与模块边界

依赖只能从上往下：`app → ui → services → engine / vision / game / data / system → geometry、config、version`。

**每一层里都是同一条规矩**：只有大乱斗用的放 `aram/`，只有云顶用的放 `tft/`，两边都用的放在外面。`aram/` 和 `tft/` 互相不引用。`tests/` 和源码同样分。

`tests/test_architecture.py` 会检查引用方向、两个模式有没有互相引用、哪些层不能用 Qt，以及单个文件不超过 450 行。

| 目录（`src/grandmaster/` 下） | 两边共用 | 大乱斗 `aram/` | 云顶 `tft/` | 约束 |
|---|---|---|---|---|
| `app/` | `gui` 桌面程序、`cli` 命令行、`selftest` 打包后的自检 | | `cli_tft`、`cli_tft_client` | 只负责启动和拼装 |
| `ui/` | `window` 拼装；`modes` 两个模式各有哪些页面；`shell/` 侧栏和英雄页头；`ingame/` 游戏内提示；`theme/` 外观 | `pages/aram/` 一页一个文件，`widgets/aram/` 自绘控件 | `pages/tft/`、`widgets/tft/` | 不直接联网、截屏、读客户端，都通过 `services` |
| `services/` | `controller` 一局游戏的进展；`game_watcher` 轮询，也在这里自动接受对局；`quick_chat` 快捷发话；`update_service` 程序更新；`workers` 各用各的线程池 | `data_service` 加载和更新数据；`scan_service` 识别；`scan_policy` 什么时候看、`card_tracker` 看到之后显示什么、`round_tracker` 现在是第几轮（都是纯规则）；`my_record` 什么时候读自己的战绩；`players` 查这一局的队友和对手；`post_game` 赛后小结；`bench` 自定义房间里换替补席上的英雄 | `service` 加载和更新数据；`recorder` 记自己的对局；`choices` 选了哪张海克斯；`rounds` 每个回合的金币、等级、血量；`export` 把对局导出成 CSV | 线程、定时器、Qt 信号都放这一层；后台线程只能通过信号回到主线程 |
| `engine/` | `stats` 收缩与区间 | `augments` 英雄基线 Δ 与卡池过滤、`rounds` 每轮会出哪些卡、`reroll` 重随期望、`champions` 换人与骰子、`items` 完整出装与命运之武器、`bands` 前 5% 与娱乐局对比、`my_record` 自己的胜率、`players` 队友和对手最近打得怎么样、`post_game` 打完谁 C 谁坑、`usual` 平时大家打成什么样（量出来的数） | `comps` 阵容排行、弈子带装、装备强度；`augments` 海克斯按给什么分组；`review` 自己的对局、`table` 对局排成表（页面和导出共用） | 纯 Python |
| `vision/` | `capture` 截屏、`ink` 处理卡名图像和指纹、`ocr` 识别后端、`reader` 读一张卡名、`matcher` 卡名匹配 | `cards` 找卡框定位置、`scanner` 串起来、`debug` 存排查截图 | `cards` 选海克斯的界面、`hud` 自己的数字 | `matcher` 保持纯 Python |
| `data/` | `bundled` 安装包自带数据、`freshness` 上次确认数据是最新的是什么时候、`icon_urls` 图标地址规则 | `source` 下载与校验（多镜像并发、SHA-256、`data-v<seq>`）、`dataset`、`match_history` 战绩原文怎么读、`my_games` 自己的对局、`players` 别人最近的对局、`post_game` 刚打完的一局（后两样只在内存里） | `source` 和 `tencent` 下载、解析国服资料，`model` 数据结构和查找，`game_names` 游戏里的名字；`stats` 统计数据的结构和解析，`stats_source` 下载和缓存；`local` 在自带的和缓存的里面挑新的；`journal` 自己的对局、`details` 战绩里自己的羁绊和伤害这些 | 纯 Python + requests |

不分模式的：

| 目录 | 职责 | 约束 |
|---|---|---|
| `game/` | `lcu/` 客户端、`live` 游戏内（127.0.0.1:2999）、`mode` 分清大乱斗和云顶、`tft_client` 云顶的独立客户端 | **只读 GET**，只有三个例外：`LcuClient.accept_ready_check`、`LcuClient.say_in_champ_select` 和 `LcuClient.swap_in_custom_room`（第 3 节第 1 条） |
| `system/` | `windows` 找窗口和防截屏、`process` 查进程、`hotkey` 对局里的按键（只问按键状态：登记热键在国服的游戏里收不到，也不装键盘钩子，见文件开头）、`chat_keys` 快捷发话的按键、`typist` 替玩家打字（只有这里会模拟按键）、`elevation` 管理员身份、`single_instance`、`updater`（Velopack）、`update_ask` 几个源同时问、`update_sources` 从哪里更新 | Win32 API 只写在这里、`vision/ocr` 和 `ui/theme/titlebar`；不是 Windows 时要优雅降级 |
| `geometry`、`config`、`version` | 矩形、设置与默认值迁移、程序名与版本号 | 改设置默认值要递增 `PROFILE_VERSION` 并写迁移；存设置和更新的旧标识不能改 |

其他目录：`packaging/` 打包和发布脚本（改资源路径要同步）：`bundle_data.py`、`bundle_tft.py` 把两个模式的数据和图标放进安装包，`constraints.txt` 打包用的依赖版本，`release_plan.py` 算版本号和更新说明，`check_delta.py` 试装增量包，`trial_line.py` 发试用版，`mirror_cnb.py` 把新版本同步到国内，`try_update.py` 真的更新一次；`changes/` 每个改动一个更新说明；`docs/dev/` 各模块的详细约定，`docs/ROADMAP.md` 路线图；`tools/work.sh` 多对话分目录开发与合并，`tools/trial.sh` 把一个分支做成试用版，`tools/render_ui.py` 把每个页面渲染成图片并检查放不下的文字，`tools/measure_usual.py` 量平时大家打成什么样；`tests/` 和源码同样分层；`.github/workflows/`：`ci.yml` 测试，`release.yml` 打包和发布，`ocr-check.yml` 识别检查，`tft-data.yml` 云顶资料检查，`ui-preview.yml` 界面预览。

## 3. 不能碰的线

1. **只读，只有三个例外：自动接受对局、快捷发话、自定义房间里换替补席上的英雄**：其余只用 LCU 和 Live Client 的只读接口及截屏。不读写游戏内存、不注入、不装键盘钩子、不模拟鼠标、不自动选人或选海克斯。模拟键盘只有快捷发话打字这一处。
   - 自动接受（`services/game_watcher.py`，设置 `auto_accept`）是作者 2026-12 同意加的，国服真机上用过，有效。规则上是灰色的（见 README「合规说明」），所以这几条不要改：默认关闭，升级也不能替人打开；自己点过接受或拒绝的以自己点的为准；开关旁边写明账号风险。
   - 找到对局就直接接受，没有倒数和取消：v0.19 有过一个倒数小窗，作者用过以后觉得挡画面，2026-12-24 要求去掉，不要再加回来。
   - 不要加随机延迟之类装成真人的做法，也不要在它前后接自动排队、自动选人：连起来就是挂机。
   - 快捷发话（`services/quick_chat.py`，设置 `quick_chat`）是作者 2026-12-24 同意加的：对局里替玩家把短语打进聊天框，选人时交给客户端发。没查到有人因此被封，官方也没说过允许，所以这几条不要改：默认关闭，升级也不能替人打开；玩家自己挑好一句、松开键才发，松开一次只发一句；不做连发、定时发、按局势自动发；不加随机停顿之类装成真人的做法；短语里不带队友和对手的战绩；设置里写明账号风险。
   - 会模拟按键的只有 `system/typist.py`，只有 `services/quick_chat.py` 能用它。听按键只问那一个键现在按着没有，只在英雄联盟的窗口在最前面、正在选人或者对局中的时候问；别的键不问、不记。不要打开游戏的进程，也不要往游戏窗口发消息。
   - 替补席换人（`services/aram/bench.py`、`ui/pages/aram/bench.py`）是作者 2026-12-24 要的，不用等客户端界面上的三秒冷却。先只放在试用版里，作者在国服的自定义房间里试过，几乎马上就换到，同一天决定公开。**只在自定义房间里能用，这条不要改**：那三秒是 Riot 14.13 专门为了不让人抢替补席加的，匹配到的对局里抢走的是队友本来能换的英雄。所以 `LcuClient.swap_in_custom_room` 每次发之前都重新问客户端，明说是自定义房间才发，读不到、说不清的都当作不是；不要加开关，也不要放宽。一次只换玩家点的那一个，不自己挑、不自己换；没换到会接着试几秒，换到、取消、不在替补席上了就停，一次最多试 40 次。页面上写明账号风险，和「房间里有别人的话先说一声」。
   - 发给客户端的只有这几个请求：`/lol-matchmaking/v1/ready-check/accept`、选人聊天的 `/lol-chat/v1/conversations/<选人的那个>/messages`，和自定义房间里换人的 `/lol-champ-select/v1/session/bench/swap/<英雄>`。这几条 `tests/test_architecture.py` 都会检查。要加别的写操作，先问作者。
2. **只查这一局里的人，查完就忘**：队友和对手的战绩（`services/aram/players.py`，设置 `lookup_players`）是作者 2026-12-24 同意加的，默认关闭。只在海克斯大乱斗里查正在打的这一局的人，一个人查一次；离开这一局就从内存里清掉，不写文件、不进日志、不上传、不发到聊天里。
   - 名字被游戏藏起来的（`nameVisibilityType` 是 `HIDDEN`）、设成不公开战绩的（`privacy` 是 `PRIVATE`）不查。选人接口里另有一个打乱过的编号 `obfuscatedPuuid`，别的工具会拿它还原出是谁，我们不做：Riot 明确禁止识别被游戏藏起来的玩家。
   - 查来的这些战绩不拿来打分、排高低，也不写「坑」「躺」这类话：只数局数、胜场和杀人数。
   - 赛后小结（`services/aram/post_game.py`，设置 `hud_post_game`）是作者 2026-12-24 要的，是唯一给人打分的地方。只评刚打完的这一局，只看这一局结算时的数据；只写英雄，玩家的名字和编号读到就丢；只给玩家自己看，不发到聊天里，也不做一键发送、一键复制；只放在内存里，下一局开始就清掉。不要和上面查来的战绩合在一起，也不要攒起来算谁的水平高：Riot 不许第三方另做一套水平分。这几条 `tests/test_architecture.py` 会检查。
   - 不做输入名字查任何人、不存「遇到过谁」，不批量抓取腾讯的非公开接口。要做先问作者。
3. **数据协议**：aramhex-data 不可商用，分发时保留署名和协议文件（`packaging/bundle_data.py` 已处理）。
4. **云顶不做局内提示**：Riot 允许开局前就定好的固定推荐，不允许随局内情况变化的建议，也不能追踪对手；它的说法是「先自己打，打完再分析」。所以局中只能读屏记下自己的东西：选过的海克斯，和每个回合的金币、等级、血量（`tft_record`，默认关闭；后三样是作者 2026-12-23 同意加的），打完在「对局」和「数据」页看。战绩里自己的羁绊、伤害、剩余金币这些打完再读，也存（作者 2026-12-24 要的）；同局别人的现在一样都不存。局中不要加悬浮面板、强度提示或「现在该拿什么」，不要读对手的盘面和血量。再要多记别的，先问作者。快捷发话在云顶里也不能用，因为它要弹短语面板。
5. **仓库是公开的**：不提交版权图片（作者头像只在本机设置里选；英雄头像、海克斯和装备图标只在打包时下载进安装包；带官方图标的截图也不提交）、密钥和个人信息。
6. **网络**：使用者在国内，GitHub 经常连不上。任何联网都必须在后台线程、有短的连接超时，并且不能阻塞读客户端和截屏识别（`services/workers.py` 里联网、读客户端、截屏识别、发快捷短语各用各的线程池）。
7. **更新的要求**：每次更新都要是增量的，国内要下得到，数据跟着软件一起下载，平时尽量不联网。具体见第 6 节和 `docs/dev/release.md`。

## 4. 动手前看哪份

| 要改什么 | 先看 |
|---|---|
| 大乱斗的数据、评分、识别、战绩、赛后小结，快捷发话 | `docs/dev/aram.md` |
| 云顶的资料、统计、读屏、自己的对局 | `docs/dev/tft.md` |
| 界面 | `docs/dev/ui.md` |
| 打包、发布、试用版、程序更新、依赖版本、程序图标 | `docs/dev/release.md` |
| 新的推荐思路、新的数据来源 | `docs/dev/tried.md`（试过、没合并的），`docs/ROADMAP.md` |

里面写的是量出来的数、真机上试过的结果和为什么这样做。改了做法，同一次把那一份也改了；新知道的事写进对应的那份，不要塞回这里。

## 5. 开发与测试

```bash
pip install -e ".[gui,dev]"
QT_QPA_PLATFORM=offscreen pytest -n logical          # 全部测试（界面测试用无窗口模式），几个一起跑
bash tools/get_data.sh ../aramhex-data               # 下载最新一期真实数据，几秒就好，不用克隆整个仓库
GRANDMASTER_REAL_DATA=../aramhex-data pytest             # 加上真实数据的回归检查

grandmaster champs --top 20
grandmaster augments 亚索 --rarity gold                  # 含分段对比
grandmaster pick 亚索 鼓声暴起低音轰鸣 暴击律动 神圣干预
grandmaster ocr-test 截图.png --crop
grandmaster tft update                                   # 云顶资料：下载、查询
grandmaster tft show 阿狸
grandmaster tft comps                                    # 云顶阵容排行；items 全部装备强度，items 阿狸 看他带什么
```

- 测试不要访问真实网络：控制器测试里关掉 `auto_update_data` 和 `auto_update_app`，或者注入假的 HTTP 会话。
- 改了界面要运行 `tools/render_ui.py` 渲染检查，改了 `vision/` 要在 Windows 上测识别，具体做法见第 4 节对应的那份。

## 6. 更新与发布

改代码、改打包、发布时都要守住这几条。

1. **每次更新都要是增量的**：使用者在国内连 GitHub 很慢，几 MB 和 60 MB 差别很大。最新版里没有 `-delta.nupkg`，又不是特意换了图标或升级了 vpk（见下文），就是出了问题，先查清原因再发下一版。查看：`gh api repos/Luffy180910/Grandmaster/releases/latest --jq '.assets[].name'`。
2. **国内要下得到**：软件先从国内的 CNB 更新，连不上再用 GitHub。每次发布后自动同步过去，两边的文件必须一模一样。
3. **数据跟着软件一起下载**：两个模式的数据、统计和图标都放进安装包，装好不联网就能用。有了新数据就发新版本，不要做成打开软件以后再去下载。新加一种数据或图标时，打包脚本（`bundle_data.py`、`bundle_tft.py`）和打包后的自检（`app/selftest.py`）一起加上。
4. **平时尽量不联网**：只有每天查一次新版本（`update_service.CHECK_HOURS`）。数据一周没确认过、又没有新版本时才单独去查（`Controller._refresh_data`、`data/freshness.py`），安装包里没有的图标用到才下。不要加每次启动、每次打开某一页就发的请求；设置里的手动更新随时可以。
5. **没更新成要说出来**：两边都连不上时显示失败，不能显示「已是最新」；增量包装不上时自动改下完整包，断了能接着下。
6. **不打扰人**：都在后台做，对局中不检查；下载好以后关掉程序时自动装，不强制重启。
7. **先演练再发布**：改了打包、更新、依赖版本或程序图标，先推送到 `refactor/` 开头的分支：它照正式发布的步骤打包、自检、生成并试装增量包，但不发布；再用这个分支的更新代码从国内和 GitHub 各更新一次，真的装上，有试用版时换过去、换回来也走一遍（`try_update.py`）。都通过了才合并：更新代码要是坏了，装出去的软件就再也收不到更新，没法远程修好。其他改动跑完测试就行，推送后不用守着等结果，下次动手前再看一眼上一版有没有增量包。
8. **合并到 `main` 就等于发布**：几分钟后自动上线，使用者的软件下次检查时就会自动下载。作者 2026-12 定的：
   - **不用先问**：改文字、调布局、修小毛病。全部测试通过就合并发布，发完告诉作者改了什么。
   - **要先问**：更新和打包、联网、自动操作、新功能，以及去掉功能、删除发布过的东西、拿不准算不算小改动的。可以先发试用版，作者试过再问。碰到第 3 节规矩的，动手做之前就要问。

### 版本号和更新说明

- 版本号 `主.次.数据期数` 是发布时由 `packaging/release_plan.py` 按已经发布的标签和 `changes/` 里的说明文件自动算的，**不用手动改**。
- **使用者看得出来的改动，在 `changes/` 里加一个独立的说明文件**，写法见 `changes/README.md`。没有说明就不单独发新版本，跟着下一期数据一起发出去。
- **不要删除最新的几个 Release**，已安装的用户靠它们增量更新。
- 怎么发布、怎么发试用版（`bash tools/trial.sh`）、增量包为什么会断、国内的 CNB，都在 `docs/dev/release.md`。

## 7. 多智能体协作

1. **一对话一目录（`tools/work.sh`）**：多个对话同时开发时，不要共用主文件夹（一个对话切分支或改文件会踩到另一个）：
   - `bash tools/work.sh new feat/<主题>`：从最新 `origin/main` 建分支并创建独立 worktree 文件夹（修复用 `fix/`，动到打包或更新用 `refactor/`），新对话直接开在那个文件夹里；
   - `bash tools/work.sh list`：动手前看看还有哪些分支在改、落后 `main` 多少、有没有和别的对话改到同一个文件；
   - `bash tools/work.sh land "一句话说清改了什么"`：拉取最新 `origin/main` 合并、跑完全部测试再推送（期间如果别的对话先合进了 `main`，会自动把新改动合进来重跑一遍测试；动到打包或更新的文件必须先演练过再加 `--rehearsed`）；
   - `bash tools/work.sh done feat/<主题>`：发布成功后删掉已合并的分支和独立文件夹。
2. **版本号不会撞**：每个对话各自在 `changes/` 里新建自己的英文名说明文件，不要改同一个文件；CI 的 `release.yml` 按队列串行跑，先后合并会自动递增各自的版本号。发试用版用 `bash tools/trial.sh`，会自动保留其他对话正在试的改动。
3. **先读后改，改动要小**：先看第 4 节对应的文档确认现状和设计意图，不重复造轮子，不破坏已有抽象。
4. **每次改动跑测试**：至少跑受影响的模块和全部无界面测试；只能在真实 Windows 客户端验证的部分要写明。
5. **风格**：注释、文档、提交信息用简体中文，说明为什么改；类型注解完整（`from __future__ import annotations`），不可变数据用 `dataclass(frozen=True)`。
6. **交接**：注明分支名（及所在文件夹）、改了什么、跑过哪些验证和结果、还剩什么没做。
