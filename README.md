<div align="center">

# Grandmaster

**英雄联盟国服「海克斯大乱斗」与「云顶之弈」的 Windows 桌面助手**

选人 · 选海克斯 · 出装 · 对局预测 —— 建议直接叠在客户端和游戏画面上，不用切窗口。

[下载最新版](../../releases/latest) · [国内下载（安装版）](https://cnb.cool/Luffy180910/Grandmaster/-/releases/latest/download/Grandmaster-windows-Setup.exe) · [国内下载（免安装版）](https://cnb.cool/Luffy180910/Grandmaster/-/releases/latest/download/Grandmaster-windows-Portable.zip) · [开发记录](#开发记录) · [路线图](docs/ROADMAP.md)

</div>

---

| 选人面板（客户端上） | 出装面板（游戏里） |
|---|---|
| ![选人面板](docs/screenshot-hud-champ-select.png) | ![出装面板](docs/screenshot-hud-build.png) |

## 一览

| | 时刻 | 做什么 | 显示在哪 |
|---|---|---|---|
| 大乱斗 | **选人** | 当前英雄和替补席比：换谁、胜率差多少；掷骰子值不值 | 客户端右边的悬浮面板，不挡画面 |
| 大乱斗 | **选海克斯** | 每张卡的档位和相对本英雄的胜率差；**哪些卡可以白白重随**、最好的那张值不值得赌 | 游戏画面上每张卡的底部（三选一、四选一都支持） |
| 大乱斗 | **出装** | 完整六件、第四到六件的候选；按对面偏法术还是物理先推防装；开局按身上的钱告诉你先买哪个配件 | 游戏画面左侧，开局和阵亡时自动显示，`Ctrl+Alt+B` 随时开关 |
| 云顶 | **备战** | 阵容、弈子、装备的强度，海克斯效果，D 牌要花多少钱 | 助手窗口，局中不在画面上出主意 |
| 云顶 | **对局预测** | 摆好双方棋盘，模拟上千局算胜率，回放打起来的样子，帮你找更好的站位 | 助手窗口「对局预测」页 |

面板点击穿透，只在客户端或游戏在最前面时显示。

## 海克斯大乱斗

- **选人建议**：当前英雄对比替补席上每一个，换谁、多多少胜率；掷骰子分「旧英雄还能换回」和「换不回」两种情况给期望。平时首页是全部英雄的头像，按胜率分段排好，点一个看他的海克斯和出装。
- **海克斯三选一**：截屏认出卡名，在每张卡下面标出档位和胜率差。最后只拿一张，所以**重随不是最好的那几张没有任何损失**，工具会直接告诉你先重随哪几张；前 5% 玩家和娱乐局差别明显的卡单独标出。鼠标停在海克斯上看中文效果和具体数字。
- **出装**：三件套 + 鞋 + 后两件；命运之武器首件参考、「升级：X」类海克斯联动。
- **替补席秒换**：选人时点一下替补席上的英雄就换，不用等三秒冷却；冷却中的也能先点上排着。
- **队友和对手**：进选人查四个队友，进加载界面查对面五个，看最近一二十局海斗的胜负和场均数据。名字被藏起来、战绩不公开的查不到。
- **赛后小结**：十个人各打几分，谁 C、谁坑、为什么。按出装分清每个人是打伤害、承伤还是帮队友，坦克和辅助不会因为伤害低就算坑。
- **我的战绩**：自己每个英雄、每个海克斯打了几局、胜率多少，旁边是大家的胜率。

| 队友对手 | 赛后小结 |
|---|---|
| ![队友对手页](docs/screenshot-players.png) | ![赛后小结页](docs/screenshot-post-game.png) |

| 海克斯 | 完整出装 |
|---|---|
| ![海克斯页](docs/screenshot-augments.png) | ![完整出装](docs/screenshot-build.png) |

<sub>截图里的名字和对局都是编的；仓库里不放官方图片，头像用文字代替，安装版里是官方头像和图标。</sub>

## 云顶之弈

在侧栏切换模式。

- **阵容 / 弈子 / 装备**：外服高分段的名次，可以选大师以上、宗师以上或王者。阵容看固定成员、谁带什么、可以换谁；装备按「同一个弈子带这件比带别的好多少」排，不是谁在带它。
- **海克斯**：棱彩、黄金、白银全部海克斯的效果，按给金币、给装备、给弈子分组。
- **对局预测**：摆好双方弈子、星级、站位、三件装备和强化符文，用内置的 Rust 战斗内核 [tft-sim](https://github.com/Luffy180910/tft-sim) 模拟上千局，给出胜率、预计扣血和每个弈子的表现。
  - **战斗回放**：在 8×7 棋盘上播放代表局、己方赢的一局、敌方赢的一局，能暂停、倍速、拖时间轴，看走位、血蓝护盾和谁在集火谁。
  - **站位寻优**：点「优化己方站位」，先按站位规则搜一遍，再和原站位用同样的随机种子对打终审，只给不会更差的方案。
  - **读屏识别**：备战或侦查时点「识别当前画面」，离线认出双方弈子、星级和装备填进棋盘；认不准的格子标出来让你点选，越用越准。
- **D 牌概率**：按费用、等级、已有张数、同行抢牌和卡池稀释，算出 D 到想要的星级平均要多少钱、手上的钱有多大把握，以及先升级还是直接 D。
- **对局 / 数据**：自己每局的名次、阵容、选过的海克斯和每个回合的金币、等级、血量；列成表可以排序，能导出成 Excel 打得开的 CSV。
- **路飞桌宠**：对局里有个像素路飞走来走去，说几句刚发生的事；按住 F7 在鼠标旁展开菜单，一键截图、识盘、开主窗口。不教你下一步怎么打。

## 两个模式都有

- **自动接受对局**：找到对局直接接受。人不在电脑前时记得关掉。
- **快捷发话**：按住 F6，短语出现在鼠标旁，移到要说的那句上松开就发给队友。国服游戏以管理员身份运行，助手也要用管理员身份打开，不然游戏里按了没反应。
- **出错记录**：程序发现自己出错时，把当时的画面、状态和日志存在本机，不上传；`Ctrl+Alt+J` 手动存一份。在「设置 → 出错记录」里打包发出去。
- **系统托盘**：点关闭默认藏进托盘，游戏内提示和桌宠照常工作。
- **个性化**：昵称、签名、头像、深浅外观和六种强调色。侧栏每一页写着 `[1]`、`[2]`……，按数字键直接打开，`[0]` 是设置。QQ 粉丝群 1012710508。

## 和别的工具有什么不同

市面上的海斗站点大多只给「英雄 × 海克斯」的原始胜率。这个项目把重点放在**决策**上：

1. **扣掉英雄本身的强弱**：强势英雄拿什么胜率都高。评分统一用 `Δ = 该组合胜率 − 本英雄总体胜率`，再以所有英雄上的平均效应为先验做贝叶斯收缩（Beta-Binomial），小样本组合不会乱跳。
2. **卡池过滤**：只有 1~5 局的「英雄 × 海克斯」多半来自随机授予，说明它不在这个英雄的卡池里，不参与排名和重随计算。
3. **重随决策**：重随非最优卡的期望收益是 `E[max(b, X)] − b`，没有损失；重随最优卡才有风险，收益是 `E[max(m, X)] − b`（m 为其余卡里最好的）。
4. **云顶用模拟说话**：不是查表，而是把你摆的棋盘真的打上千遍，胜率、站位和 D 牌都给出能核对的数字。

## 安装与运行

### 直接使用（推荐）

到 [Releases](../../releases/latest) 下载，打不开 GitHub 时用国内的地址，文件一样：[安装版](https://cnb.cool/Luffy180910/Grandmaster/-/releases/latest/download/Grandmaster-windows-Setup.exe)、[免安装版](https://cnb.cool/Luffy180910/Grandmaster/-/releases/latest/download/Grandmaster-windows-Portable.zip)。

| 文件 | 说明 |
|---|---|
| `Grandmaster-windows-Setup.exe` | 安装版，装在当前用户目录，不需要管理员权限，建开始菜单和桌面快捷方式。卸载在「设置 → 通用」最下面，设置和战绩默认留着 |
| `Grandmaster-windows-Portable.zip` | 免安装版，解压后运行 `Grandmaster.exe`，不要了直接删掉文件夹 |

两种都会**自动更新**：每天查一次新版本，先走国内、连不上再走 GitHub，后台只下载变化的部分（通常几百 KB 到两三 MB），关闭程序时装好。两个模式的数据和图标都在安装包里，装好不联网就能用。

### 从源码运行

需要 Windows 10/11、Python 3.11+。

```powershell
git clone https://github.com/Luffy180910/Grandmaster.git
cd Grandmaster
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[gui,winocr]"      # 可选再加 rapidocr：pip install -e ".[rapidocr]"
grandmaster-gui                     # 或 python -m grandmaster
```

### 使用前检查

- 游戏窗口模式选 **无边框** 或 **窗口**，全屏独占时悬浮窗显示不出来。
- 识别卡名用 Windows 自带的文字识别，需要中文（简体）的「光学字符识别」组件。缺的话「设置 → 大乱斗」会写原因；可以在 设置 → 时间和语言 → 语言和区域 → 中文(简体) → 语言选项 里下载，或用管理员 PowerShell 运行 `Add-WindowsCapability -Online -Name "Language.OCR~~~zh-CN~0.0.1.0"`。
- 国服客户端由 WeGame 以管理员权限启动时，助手可能要**右键 → 以管理员身份运行**才连得上客户端、收得到游戏里的热键。
- 识别有问题时，在选海克斯的界面按 `Ctrl+Alt+H` 存一张截图（「设置 → 大乱斗 → 打开截图文件夹」），再用 `grandmaster ocr-test 截图.png` 试。

## 命令行

```powershell
grandmaster champs --top 20                          # 英雄胜率排行
grandmaster augments 亚索 --rarity gold              # 某英雄的海克斯排行（含前 5% 与娱乐局对比）
grandmaster pick 亚索 鼓声暴起低音轰鸣 暴击律动 神圣干预   # 比较几张海克斯，含重随建议
grandmaster build 亚索 --owned 命运之武器             # 出装建议
grandmaster ocr-test 截图.png                        # 用一张游戏截图试识别
grandmaster lcu                                      # 检查客户端连接
grandmaster tft comps --rank gm                      # 云顶阵容排行：master / gm / chal
grandmaster tft items 阿狸                            # 某个弈子的装备排行
grandmaster tft odds                                 # D 牌期望与命中概率
grandmaster tft pos                                  # 站位寻优
grandmaster tft vision learn 录像.mp4                # 从录像或截图批量补充识别样本
```

```
亚索（基线 59.12%）· gold 卡池 45 张，平均 Δ-3.1%
 ★ [S] 鼓声暴起 低音轰鸣  Δ +7.6%  胜率 66.7%  → 推荐选择
   [C] 暴击律动       Δ -2.1%  胜率 57.0%  → 重随收益很小
   [D] 神圣干预       Δ -6.1%  胜率 53.1%  → 重随收益很小
推荐「鼓声暴起 低音轰鸣」（S +7.6%）
```

## 架构

依赖只能从上往下；每一层里，只有大乱斗用的放 `aram/`，只有云顶用的放 `tft/`，两边互不引用。`engine`、`vision`、`game`、`data` 不依赖 Qt，可以在任何系统上测试。

```mermaid
flowchart TD
    app["app · 启动与命令行"] --> ui["ui · 界面与悬浮层"]
    ui --> services["services · 线程与信号"]
    services --> engine["engine · 评分 / D牌 / 站位"]
    services --> vision["vision · 截屏识别"]
    services --> game["game · 客户端接口"]
    services --> data["data · 统计与资料"]
    services --> system["system · Win32 与更新"]
    engine --> sim[("tft-sim · Rust 30Hz 内核")]
    engine --> base["geometry · config · version"]
    vision --> base
    game --> base
    data --> base
    system --> base
```

## 开发记录

从 2026-12-20 第一个版本到 `v0.39`，9 天里 **251 次提交、45 个正式版本**。下图按三条主线还原真实的演进脉络：`aram` 大乱斗、`tft` 云顶、`infra` 界面与发布，标签为对应版本号。

```mermaid
%%{init: {"theme": "base", "gitGraph": {"mainBranchName": "main", "showCommitLabel": true, "rotateCommitLabel": true}, "themeVariables": {"fontFamily": "ui-monospace, SFMono-Regular, Menlo, monospace", "fontSize": "12px", "git0": "#2f4a73", "git1": "#8a5a6a", "git2": "#3f7a6e", "git3": "#9a7b4f", "gitBranchLabel0": "#ffffff", "gitBranchLabel1": "#ffffff", "gitBranchLabel2": "#ffffff", "gitBranchLabel3": "#ffffff", "commitLabelColor": "#1c1c1c", "commitLabelBackground": "#f4f1ea", "tagLabelColor": "#1c1c1c", "tagLabelBackground": "#ffffff", "tagLabelBorder": "#1c1c1c"}}}%%
gitGraph
  commit id: "12-20 海斗助手" tag: "v0.1"
  branch aram
  checkout aram
  commit id: "游戏内悬浮层"
  checkout main
  merge aram tag: "v0.4"
  branch infra
  checkout infra
  commit id: "Velopack 增量更新"
  checkout main
  merge infra tag: "v0.5"
  checkout aram
  commit id: "前5%对比 · 完整出装"
  commit id: "重做海克斯识别"
  checkout main
  merge aram tag: "v0.13"
  branch tft
  checkout tft
  commit id: "12-23 云顶之弈"
  commit id: "局中读屏 · 对局页"
  checkout main
  merge tft tag: "v0.18"
  checkout infra
  commit id: "国内 CNB · 试用版"
  checkout main
  merge infra tag: "v0.21"
  checkout aram
  commit id: "12-24 快捷发话 · 赛后小结"
  checkout main
  merge aram tag: "v0.24"
  checkout infra
  commit id: "Paper Terminal 改版"
  commit id: "改名 Grandmaster"
  checkout main
  merge infra tag: "v0.28"
  checkout aram
  commit id: "12-25 替补席秒换"
  checkout main
  merge aram tag: "v0.30"
  checkout infra
  commit id: "12-26 Mac 打包 · 出错记录"
  checkout main
  merge infra tag: "v0.33"
  checkout tft
  commit id: "12-28 接入 tft-sim"
  commit id: "离线读屏 · Few-shot"
  commit id: "D 牌概率"
  checkout main
  merge tft tag: "v0.37"
  checkout tft
  commit id: "12-29 战斗回放"
  checkout main
  merge tft tag: "v0.38"
  checkout tft
  commit id: "站位寻优 · 路飞菜单"
  checkout main
  merge tft tag: "v0.39"
```

<details>
<summary>几个关键节点</summary>

| 日期 | 版本 | 变化 |
|---|---|---|
| 12-20 | v0.1 | 海斗助手：选人、海克斯、出装三个时刻的推荐 |
| 12-20 | v0.4 | 建议直接叠在客户端和游戏画面上 |
| 12-21 | v0.5 | 接入 Velopack，只下载变化的部分 |
| 12-22 | v0.12 | 重做海克斯识别；代码按层重构 |
| 12-23 | v0.14 | 新增云顶之弈模式 |
| 12-23 | v0.20 | 更新多一个国内来源（CNB） |
| 12-24 | v0.24 | 快捷发话、队友对手战绩、赛后小结 |
| 12-24 | v0.25 | 界面按 Paper Terminal 设计系统重做 |
| 12-24 | v0.28 | 改名 Grandmaster，换上像素小人图标 |
| 12-26 | v0.32 | 云顶桌宠；能在 Mac 上打 Windows 安装包 |
| 12-28 | v0.34 | 接入 tft-sim，云顶对局胜负预测 |
| 12-28 | v0.36 | 离线棋盘识别，3D 视觉 Few-shot 检索 |
| 12-29 | v0.38 | 完整 S19 战斗引擎与 8×7 棋盘回放 |
| 12-29 | v0.39 | 站位寻优、路飞桌宠菜单 |

每一版的细节在[发布页](../../releases)。本地看完整的分支图：`git log --graph --oneline --first-parent`。

</details>

## 参与开发

先看 [AGENTS.md](AGENTS.md)：分层、测试、合并和发布的规矩；各模块的细则和试过的方向在 [docs/dev/](docs/dev/)。

```bash
pip install -e ".[dev,gui]"
bash tools/work.sh new feat/<主题>     # 一个对话一个文件夹
bash tools/work.sh test                # 全部测试约 10 秒
bash tools/work.sh shots               # 每一页画成图，列出和改之前不一样的
bash tools/work.sh land "一句话"        # 合并最新的 main、测试、推送
```

## 数据来源与统计口径

| 内容 | 来源 |
|---|---|
| 大乱斗统计 | [czgreat/aramhex-data](https://github.com/czgreat/aramhex-data)，国服各大区合计，每个版本数千万局 |
| 海克斯效果说明 | [CommunityDragon](https://www.communitydragon.org) 上公开的游戏文件，版权归 Riot Games |
| 各轮稀有度概率 | [ARAMKit](https://aramkit.cn/zh-CN/augment-rarity)；每张卡在哪几轮出按国服统计推算，见 `src/grandmaster/engine/aram/rounds.py` |
| 云顶资料 | 国服官网 lol.qq.com/tft 的公开文件，海克斯别名来自 Data Dragon |
| 云顶统计 | [tftstats](https://stats.tftsimulator.app)（[carsonhu/tftstats-site](https://github.com/carsonhu/tftstats-site)），韩服、欧服、美服高分段排位 |
| 自己的对局 | 本机客户端，加上局中读屏 |

需要知道的局限：

- 胜率是「对局结束时持有该海克斯的玩家」的胜率，是**相关关系**，不是因果。15 级才给的、任务型海克斯会受对局时长影响。
- 赛后数据只记录拿了什么，**看不到当时被放弃的选项**，所以无法直接估计「选 A 而不选 B」的效果。
- 重随卡池按等概率估计（实际权重未公开）；分段（娱乐 / 中分 / 前 5%）由数据作者按同局胜负推算，不是官方段位。
- 后续装备越贵、越晚做越容易出现在打得久或经济领先的对局里，所以只和本英雄其他成装比，并且只列至少 3% 的对局做过的。
- 「高分段 / 娱乐局用得更好」只标两边各至少 300 局、差距超过随机波动 3 倍且至少 2 个百分点的组合。
- 云顶的名次是对局结束时盘面的相关关系：高费、三星、三件套本来就更容易出现在活得久的对局里。官方接口不含国服，也没有海克斯数据，所以海克斯只有效果，没有强度。
- 对局预测是简化后的模拟，技能和装备按公开数值建模，个别机制和真实对局会有出入，当参考。
- 「战绩」「对局」是你自己的对局，局数少，20 局的胜率光靠运气就能上下差 22 个百分点。

## 路线图

只写还没做的，见 [docs/ROADMAP.md](docs/ROADMAP.md)。
