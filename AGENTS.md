# 协作说明 · hex-aram-assistant（海斗助手）

给参与开发的 AI 智能体和协作者看：项目是什么、哪些线不能碰、怎么验证和发布、以前试过哪些路走不通。动手前先读这份、`README.md` 和 `docs/ROADMAP.md`。

## 1. 项目概览

- **定位**：英雄联盟国服「海克斯大乱斗」（ARAM: Mayhem，模式代号 `KIWI`，队列 `2400`）的 Windows 桌面助手，覆盖选人（换人、骰子）→ 海克斯三选一（档位、重随）→ 出装三个场景，结果直接叠加在客户端和游戏画面上。
- **使用者**：作者本人和朋友，非商用。统计数据来自 `czgreat/aramhex-data`（CC BY-NC 4.0）。
- **技术栈**：Python 3.11+、PySide6、requests、psutil、rapidfuzz、mss、Pillow、Windows OCR（pywinrt）、Velopack（自动更新）、PyInstaller。
- **平台**：只在 Windows 10/11 运行，但 `data/`、`engine/`、`vision/matcher.py` 必须保持跨平台、不依赖 Qt，方便在 Linux CI 上测试。

## 2. 目录与模块边界

| 目录 / 文件 | 职责 | 约束 |
|---|---|---|
| `src/hexaram/data/` | 下载与校验数据（多镜像并发、SHA-256、`data-v<seq>`）、安装包自带数据、`Dataset` | 纯 Python + requests |
| `src/hexaram/engine/` | `stats` 收缩与区间、`augments` 英雄基线 Δ 与卡池过滤、`reroll` 重随期望、`champions` 换人与骰子、`items` 三件套与命运之武器、`bands` 前 5% 与娱乐局对比 | 纯 Python，不依赖 Qt |
| `src/hexaram/lcu/`、`live/` | 客户端 LCU、游戏内 Live Client（127.0.0.1:2999） | **只允许只读 GET** |
| `src/hexaram/vision/` | 截屏、OCR 后端、卡名匹配 | `matcher.py` 保持纯 Python |
| `src/hexaram/ui/` | 主窗口、游戏内提示、选人和出装面板（HUD）、热键、后台控制器 | 只有这里能用 PySide6 和 Win32 API |
| `src/hexaram/updater.py` | Velopack 自动更新 | 不是用安装包运行时要优雅降级 |
| `src/hexaram/config.py` | 设置与默认值迁移 | 改默认值要递增 `PROFILE_VERSION` 并写迁移 |
| `tools/render_ui.py` | 把每个页面渲染成图片，并检查有没有放不下的文字 | 不联网、不连客户端 |
| `packaging/` | Windows 打包、内置数据和图标、发布说明 | 改资源路径要同步打包脚本 |
| `.github/workflows/` | `ci.yml` 测试，`release.yml` 打包和发布 | 发布流程改动后要看一次 CI 结果 |

## 3. 不能碰的线

1. **只读，不自动操作**：只用 LCU 和 Live Client 的只读接口及截屏。不读写游戏内存、不注入、不模拟键鼠、不自动选人或选海克斯。
2. **不查别人**：没有作者明确同意，不做队友战绩查询；不保存其他玩家的身份信息；不批量抓取腾讯的非公开接口。
3. **数据协议**：aramhex-data 不可商用，分发时保留署名和协议文件（`packaging/bundle_data.py` 已处理）。
4. **仓库是公开的**：不提交版权图片（作者头像只在本机设置里选；英雄头像、海克斯和装备图标只在打包时下载进安装包；带官方图标的截图也不提交）、密钥和个人信息。
5. **网络**：使用者在国内，GitHub 经常连不上。任何联网都必须在后台线程、有短的连接超时，并且不能阻塞读客户端和截屏识别（控制器里联网、读客户端、截屏识别是三个独立线程池）。

## 4. 数据与统计口径

- **数据目录**：`meta.json`、`augments.json`、`heroes.json`、`hero_augments.json` 必需；`core_builds.json`、`hero_augment_items.json`、`item_metadata.json`、`bands/<casual|mid|high>/` 可选。
- **海克斯评分**：以英雄胜率为基线，在 logit 空间估计每个海克斯跨英雄的平均效应作为先验，再做 Beta-Binomial 收缩，`Δ = 收缩胜率 − 英雄基线`。卡池阈值以下的稀疏组合不参与排名和重随期望。档位 S ≥ 3.5、A ≥ 1.5、B ≥ 0、C ≥ −3.5（百分点）。
- **分段对比**（`engine/bands.py`）：`Δ前5% − Δ娱乐局`，只显示两边各 ≥ 300 局、差值 ≥ 随机波动 3 倍、且 ≥ 2 个百分点的组合（16.24 约占 4%）。阈值放松会把大量运气当成规律。
- **识别节奏**：三选一只在开局和阵亡时出现（7/11/15 级解锁后要等阵亡才能选），所以按 Live Client 的 `isDead` 和开局时间决定是否连续识别；卡片显示时只复查卡名那一条。Windows OCR 会把同一高度的三个卡名合成一行，`matcher.split_words` 按字间距拆开。识别不完整的截图保存在用户目录的 `scan-debug/`，校准截图区域和匹配时以这些真实截图为准。
- **完整出装**（`engine/items.py`）：`hero_items.json` 是对局结束时持有某件传说装备的局数，胜率只和本英雄其他成装比（向成装平均收缩），候选至少 3% 的对局做过；鞋从 `hero_item_holdings.json` 里挑，按最常做的排。对面伤害类型按对面英雄常做的法强装和物理输出装的局数比例估算，≥ 60% 偏法术、≤ 40% 偏物理时才把本英雄常做的对应防装提前。
- **全部是相关关系**：海克斯按对局结束时持有统计，任务型和后期海克斯受对局时长影响；装备统计也有同样的偏差。文字里不要编因果解释。
- **改算法前**先看 `tests/test_stats.py`、`test_augment_model.py`、`test_reroll.py`、`test_bands.py`、`test_real_data.py`，保证阈值和不变量不被破坏。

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
```

- 改界面后运行 `python tools/render_ui.py <aramhex-data> <输出目录>`，两套外观、最小窗口（`--width 1080 --height 640`）都看一遍，「放不下的文字」要是 0 处。推送到 `feat/ui*` 分支会在 Windows 上用真实字体和官方图标再跑一次（`ui-preview.yml`）。
- `docs/` 里的截图对应 README，用不带 `--icons` 的渲染结果，界面有明显变化时一起更新。
- 测试不要访问真实网络：控制器测试里关掉 `auto_update_data` 和 `auto_update_app`，或者注入假的 HTTP 会话。

### 界面约定

- 颜色只从 `theme.color()` 取，深浅两套配色都在 `theme.py`，正文对比度不低于 4.5（有测试）。麦秆黄只表示「推荐」，绿 / 红只表示胜率变高 / 变低，强调色只用在当前位置和按钮。
- 叠在客户端和游戏画面上的面板用 `theme.hud()`，始终深色。
- 控件里不要用 `setFont` 配合切换 `role` 再重新应用样式表，字体会被还原；会变字号的文字把字体写进控件自己的样式表（见 `Verdict.recolor`）。
- 界面文字写给玩家看：不出现公式、E[X]、「阈值」「初始化」这类词。

## 7. 版本与发布

- 版本号 `主.次.数据期数`，例如 `0.6.28`；tag 为 `v0.6.28`。`pyproject.toml` 的 `version` 和 `src/hexaram/__init__.py` 的 `__version__` 只写到「主.次.0」，期数由 CI 填。
- **代码有改动就要升「次」版本号**：同一个「主.次」配同一期数据的 tag 已存在时，CI 会跳过发布。
- 推送到 `main` 触发发布；每天定时检查新数据，有新一期就自动发 `v主.次.新期数`。
- 发布用 Velopack：CI 先下载上一个版本，生成增量包（通常几百 KB），再上传安装版 `Setup.exe`、免安装版 `Portable.zip`、完整包和增量包。**不要删除最新的几个 Release**，已安装的用户靠它们增量更新。
- **不要改程序图标**（`theme.py` 的 `ICON_PALETTE`、`app_icon`）：图标写在「海斗助手_ExecutionStub.exe」里，这个文件一变，Velopack 生成增量包时会因为中文文件名失败，CI 会退回只发完整包（约 50 MB）。非改不可时要知道这个代价。
- Velopack 的请求默认没有超时，国内会永远卡在「正在检查」：检查和下载都要经过 `updater.run_limited`，并且先查 GitHub 接口、再查 `releases/latest/download`。连不上要报失败，不能显示「已是最新」。`tests/test_updater.py` 用真正的 Velopack 库和本机服务器覆盖了这些情况。
- 打包时英雄头像或海克斯图标缺一成以上会中止（`--strict-icons`）：多半是 CommunityDragon 暂时连不上，重新运行即可。
- 每次发布要同时更新 `packaging/RELEASE_NOTES.md` 的「这一版的变化」。
- 当前会话不能删除 Release 和 tag，需要时请作者在 GitHub 网页上操作。
- 免安装版（Portable.zip）里没有完整包，第一次更新只能下完整包；`updater.prefetch_full_package` 负责断点续传，Velopack 看到 packages 目录里已有完整包就直接用。程序只能开一个（`ui/single_instance.py`），退出时 `os._exit`，避免后台线程拖住进程导致 Velopack 迟迟不能安装。排查更新问题先让作者点「复制更新日志」。

## 8. 多智能体协作

1. **分支隔离**：实验性改动不要直接进 `main`，用 `feat/<主题>`、`fix/<问题>` 或 `<智能体>-test` 分支。
2. **先读后改，改动要小**：先确认现状和设计意图，不重复造轮子，不破坏已有抽象。
3. **每次改动跑测试**：至少跑受影响的模块和全部无界面测试；只能在真实 Windows 客户端验证的部分要写明。
4. **风格**：注释、文档、提交信息用简体中文，说明为什么改；类型注解完整（`from __future__ import annotations`），不可变数据用 `dataclass(frozen=True)`。
5. **交接**：注明分支名、改了什么、跑过哪些验证和结果、还剩什么没做。
