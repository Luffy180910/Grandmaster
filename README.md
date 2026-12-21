# 海斗助手 · hex-aram-assistant

英雄联盟**国服「海克斯大乱斗」（ARAM: Mayhem）** 的 Windows 桌面助手。用国服对局统计数据，在三个时刻给建议：

| 时刻 | 做什么 | 显示在哪 |
|---|---|---|
| **选人** | 当前英雄 vs 替补席：换谁、胜率差多少；掷骰子的期望 | **客户端右侧的悬浮面板**（读取客户端本地接口，只读） |
| **海克斯三选一** | 每张卡的档位、相对本英雄的 Δ胜率；**哪些卡可以无损重随**、最优卡值不值得赌 | **游戏画面上每张卡下方**（截屏 + OCR 识别卡名） |
| **出装** | 三件套路线、命运之武器首件参考、「升级：X」类海克斯联动 | **游戏画面左侧的悬浮面板**，阵亡时自动显示，`Ctrl+Alt+B` 随时显示/隐藏 |

不用切到助手窗口，三个时刻的建议都直接叠在客户端或游戏画面上；面板点击穿透，只在客户端或游戏处于最前面时显示。

| 选人面板（客户端上） | 出装面板（游戏里） |
|---|---|
| ![选人面板](docs/screenshot-hud-champ-select.png) | ![出装面板](docs/screenshot-hud-build.png) |

> 本工具只给建议：**不读写游戏内存、不注入、不自动选人或选海克斯**。

![海克斯三选一](docs/screenshot-augments.png)

| 选人对比 | 游戏内悬浮提示 |
|---|---|
| ![选人](docs/screenshot-champ-select.png) | ![悬浮窗](docs/screenshot-overlay.png) |

## 和现有工具有什么不同

市面上的海斗站点和插件大多只给「英雄 × 海克斯」的原始胜率或梯度。这个项目把重点放在**决策**上：

1. **英雄基线校正**：强势英雄拿什么胜率都高。评分统一用 `Δ = 该组合胜率 − 本英雄总体胜率`，并且先在所有英雄内部估计每个海克斯的平均效应，再以它为先验做贝叶斯收缩（Beta-Binomial），小样本组合不会乱跳。
2. **卡池过滤**：数据里有些「英雄 × 海克斯」只有 1~5 局（来自随机授予海克斯的效果），说明它不在该英雄的卡池里。这类组合不参与排名和重随期望计算。
3. **重随决策**：每张卡可以重随一次、换成同稀有度的另一张。因为最后只拿一张，**重随非最优卡没有任何损失**，期望收益 `E[max(b, X)] − b`；重随最优卡才有风险，期望收益 `E[max(m, X)] − b`（m 为其余卡里最好的）。工具会直接告诉你先重随哪几张。
4. **选人决策**：替补席换人的胜率增益；掷骰子时分别给出「旧英雄还能换回」和「换不回」两种期望。

## 安装与运行

### 直接使用（推荐）

到 [Releases](../../releases) 下载最新的 `HexAram-windows.zip`，解压后运行 `HexAram.exe`。安装包里**自带打包时最新的对局数据和装备图标**，启动时直接读取，不用等下载；随后在后台联网检查，有新数据就自动更新（可在「设置 → 数据」关闭）。

发布规则（GitHub Actions 自动完成）：

- 标签格式 `v<程序版本>-data<数据更新序号>`，例如 `v0.3.0-data28`。
- 每天北京时间 10:23 检查一次 aramhex-data，有新数据就自动打包发布一个新版本，每期数据各一个安装包。
- 改代码后，修改 `pyproject.toml` 和 `src/hexaram/__init__.py` 里的版本号并推送到 main，也会发布新版本。
- GitHub 会停用 60 天没有任何提交的仓库里的定时任务，到时在 Actions 页面重新启用即可。

### 从源码运行

需要 Windows 10/11、Python 3.11+。

```powershell
git clone https://github.com/Luffy180910/hex-aram-assistant.git
cd hex-aram-assistant
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[gui,winocr]"      # 可选再加 rapidocr：pip install -e ".[rapidocr]"
hexaram-gui                          # 或 python -m hexaram
```

### 使用前检查

- 游戏设置 → 视频 → 窗口模式选 **无边框** 或 **窗口**（全屏独占模式下悬浮窗显示不出来）。
- OCR 用 Windows 自带的识别引擎，需要系统装有中文（简体）的「光学字符识别」组件。如果提示 OCR 不可用，「设置 → 识别与提示」会显示原因；缺中文组件时可以在 设置 → 时间和语言 → 语言和区域 → 中文(简体) → 语言选项 里下载「光学字符识别」，或用管理员 PowerShell 运行 `Add-WindowsCapability -Online -Name "Language.OCR~~~zh-CN~0.0.1.0"`。
- 国服客户端由 WeGame 以管理员权限启动时，本程序可能需要**右键 → 以管理员身份运行**才能连上客户端。
- 识别有问题时：在游戏里按 `Ctrl+Alt+H` 手动识别一次，状态栏会显示 OCR 读到的文字；或者截图后用 `hexaram ocr-test 截图.png --crop` 调试。

## 个性化

「设置 → 个人」里可以改：

- **昵称和签名**：显示在侧栏和窗口标题，用文楷字体；默认是 `Luffy` 和「lpl救世主-✌️神」。
- **头像**：默认是程序自带的头像（`src/hexaram/ui/assets/avatar.jpg`），游戏内提示条上也会显示；也可以换成别的图片（自动裁成六边形），或者改用六边形字母徽记。
- **主页**：侧栏底部的链接，默认是 luffy180910.github.io。
- **主题色**：三蓝（默认，取自 3Blue1Brown 的蓝）、黄铜、青绿、珊瑚、紫晶。
- **QQ 粉丝群**：1012710508，设置页可以一键复制群号。

## 命令行

```powershell
hexaram update                                  # 下载 / 更新数据
hexaram champs --top 20                         # 英雄胜率排行
hexaram augments 亚索 --rarity gold             # 某英雄的海克斯排行
hexaram pick 亚索 鼓声暴起低音轰鸣 暴击律动 神圣干预   # 模拟三选一（含重随建议）
hexaram build 亚索 --owned 命运之武器            # 出装建议
hexaram --band high augments 金克丝              # 只看前 5% 玩家
hexaram ocr-test 截图.png --crop                # 调试截图识别
hexaram lcu                                     # 检查客户端连接
```

示例输出（16.24 国服数据）：

```
亚索（基线 59.12%）· gold 卡池 45 张，平均 Δ-3.1%
 ★ [S] 鼓声暴起 低音轰鸣  Δ +7.6%  胜率 66.7%  → 推荐选择
   [C] 暴击律动       Δ -2.1%  胜率 57.0%  → 重随收益很小
   [D] 神圣干预       Δ -6.1%  胜率 53.1%  → 重随收益很小
推荐「鼓声暴起 低音轰鸣」（S +7.6%）
```

## 项目结构

```
src/hexaram/
  data/      数据下载（多镜像 + SHA-256 校验 + 不可变 tag）与加载
  engine/    推荐引擎：stats（收缩/区间）、augments（海克斯评分）、reroll（三选一与重随）、
             champions（换人与掷骰子）、items（出装）
  lcu/       客户端凭证发现（进程命令行 / lockfile）、只读 REST、选人会话解析
  live/      游戏内 Live Client Data API（127.0.0.1:2999）
  vision/    截屏（mss）、OCR（Windows OCR / RapidOCR）、卡名模糊匹配
  ui/        PySide6 主面板、点击穿透的悬浮窗、后台调度、全局热键
  cli.py     命令行工具
tests/       单元测试 + 界面冒烟测试 + 真实数据检查
```

核心模块（data / engine / lcu / live / vision.matcher）不依赖 Qt 和 Windows，可以在任何系统上测试：

```bash
pip install -e ".[dev,gui]"
pytest
HEXARAM_REAL_DATA=/path/to/aramhex-data pytest tests/test_real_data.py   # 用真实数据检查
```

## 数据来源与统计口径

数据来自 [czgreat/aramhex-data](https://github.com/czgreat/aramhex-data)（国服各大区合计，每个版本数千万局），协议 **CC BY-NC 4.0**：需注明来源、**不能商用**。安装包里的 `data/` 目录附带数据原样副本、署名和协议全文；本项目和安装包都只能非商业使用（目前只给自己和朋友用）。

需要知道的局限：

- 胜率是「对局结束时持有该海克斯的玩家」的胜率，是**相关关系**，不是因果。15 级才给的海克斯、任务型海克斯会受对局时长影响。
- 赛后数据只记录拿了什么，**看不到当时被放弃的选项**，所以无法直接估计「选 A 而不选 B」的效果。路线图里的众包数据就是为了解决这个问题。
- 重随卡池按等概率估计（实际权重未公开）；规则按 2026 年 Wiki 描述（每张卡可重随 1 次，同稀有度替换）。
- 分段（娱乐 / 中分 / 前 5%）由数据作者按同局胜负推算，不是官方段位。

## 合规说明

- 只用 LCU 和 Live Client 的**只读 GET 接口**，以及屏幕截图；不读内存（2026 年 10 月起 Vanguard 也已阻止第三方读内存）、不注入、不发送任何操作。
- 推荐在三张卡下方各给出评分和理由，由玩家自己决定，不替玩家选择。
- 腾讯 2015 年的《英雄联盟游戏插件公约》把「对战以外的大数据分析」列为允许，「对局内」提示属于模糊地带；任何第三方工具都有账号风险，请自行判断。
- 本工具面向国服。Riot 的开发者政策禁止面向外服的产品展示海克斯胜率，如果以后做外服版，需要改为只显示梯度和理由。
- 本项目与腾讯、Riot Games 无关。

## 路线图

见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 许可

代码：MIT。数据：CC BY-NC 4.0（来源 github.com/czgreat/aramhex-data）。

> 程序自带头像是第三方动漫形象的图片，仅供个人使用。如果以后把仓库公开，请先换掉 `src/hexaram/ui/assets/avatar.jpg` 和 `docs/` 里的截图。
