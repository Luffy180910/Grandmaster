# 大乱斗：数据、识别、战绩和发话

改 `engine/aram`、`data/aram`、`services/aram`、`vision/aram`、`services/game_watcher.py`、`system/chat_keys.py`、`system/typist.py` 之前先看这份。

**改算法前**先看 `tests/engine/aram/` 下的测试，保证阈值和不变量不被破坏。

## 数据和评分

- **数据目录**：`meta.json`、`augments.json`、`heroes.json`、`hero_augments.json` 必需；`core_builds.json`、`hero_augment_items.json`、`item_metadata.json`、`bands/<casual|mid|high>/` 可选。若数据包提供 `aramkit/stats.zip`（含 `resources-zh-CN.zip` 与 `client-data-state.json`，打包时可通过 `bundle_data.py --aramkit` 或 `release_mac.py --aramkit` 放入），`bundled_dataset_dir` 优先加载 ARAMKit 统计包（`data/aram/aramkit.py`），启用分轮次海克斯评分、双卡正协同、81 条完整 4 轮稀有度序列、分槽位（4～6 件）后期装、实测出门装与 P2 海克斯→流派/多特征敌方威胁联动（`engine/aram/linkage.py`）；`BandComparison.load` 同步支持由 `stats/high` 与 `stats/all - stats/high` 计算分段对比。
- **海克斯评分**：以英雄胜率为基线，在 logit 空间估计每个海克斯跨英雄的平均效应作为先验，再做 Beta-Binomial 收缩，`Δ = 收缩胜率 − 英雄基线`。卡池阈值以下的稀疏组合不参与排名和重随期望。档位按 ARAMKit 16.24 翻牌卡池等权分布统一标定（1–4 轮上界 P90 接近，不拆分轮次）：S ≥ 2.5、A ≥ 1.0、B ≥ −0.5、C ≥ −3.5（百分点）。
  - **高分段分层收缩**：`band == "high"` 时，由 `all - high` 构造独立非高分段后验作分层先验（`HIGH_AUG_PRIOR_STRENGTH = 1500`，英雄基线 `1000`），低样本（`n = 50~400`）高分段 RMSE 从 1.73–2.27pp 降至 ~0.90pp；`BandComparison` 仍用未收缩原始差分以免压扁差异信号。
  - **双卡协同与蓝红方偏差**：`augmentCombinations` 存在小样本高胜率筛选偏差，门槛 `SYNERGY_MIN_GAMES = 1000`、`SYNERGY_STRENGTH = 6000` 且文案展示收缩后增幅（`>= 0.8pp`）。蓝红方胜率差存在长局收敛效应（全英雄 `+4.42pp`、第 1→4 轮 `+3.62 → +2.67pp`），中心化后单卡残差 ≤ `±1.2pp`，不接入评分。
  - **离线复核脚本**：新版本 ARAMKit 到手后跑 `PYTHONPATH=src .venv/bin/python tools/calibrate_aramkit.py dist/Grandmaster/data/aramkit` 可一键复核 5 项指标与参数漂移。
- **分段对比**（`engine/aram/bands.py`）：`Δ前5% − Δ娱乐局`，只显示两边各 ≥ 300 局、差值 ≥ 随机波动 3 倍、且 ≥ 2 个百分点的组合（16.24 约占 4%）。阈值放松会把大量运气当成规律。
- **轮次和稀有度**（`engine/aram/rounds.py`、`services/aram/round_tracker.py`）：一局选四次（3、7、11、15 级）。哪几轮会出、各轮稀有度概率、稀有度差距都写在 `rounds.py`，新版本出了新海克斯要重新核对，没列出的当作四轮都会出。正常一轮里十个人稀有度相同，所以**不同稀有度的胜率不能直接比**，几张卡稀有度混着时先折算。现在是第几轮靠数选卡界面，用等级封顶、用屏幕上的卡校正。
- **海克斯说明**（`data/aram/augment_texts.py`，程序里读 `Augment.text`，鼠标停在海克斯上时显示）：统计数据里没有，打包时从 CommunityDragon 上的游戏文件拼出来，按统计数据的版本号取（`/16.24/game/…`，下载 12 MB，拼好 35 KB）。有两段文字，优先用写了具体数字的详细说明，拼不出来再用卡片上那段；**有一个数拿不准，那一段就不用**。
  - 16.24 的 238 个海克斯，编号、名字、稀有度和统计数据全部一致；210 个用上了详细说明，28 个只有卡片上那段（正文里夹着对局中才有的数，或者公式的意思不确定）。和英文 Wiki 对了 17 个，16 个一致，更万用的瞄准镜不同（文件里近战 150，Wiki 写 200）。
  - `DataValuesModeOverride` 里 `cherry` 是斗魂竞技场的数，和海斗差得多（捐赠 2000 和 1750 金币），不能用；`cdragon/arena/*.json` 也是竞技场的。
  - 站点认不出来的名字写成 `{1a2b3c4d}`，是小写以后的 FNV-1a，自己算一遍就能对上（`name_hash`）。
  - 属性编号没有公开的对照表，`STATS` 里只写对着游戏文字确认过的。遇到新的先找文字佐证再加，不要猜。
  - 说明里的「指定技能」在游戏里会换成英雄的技能名，要选到才知道是哪个。
  - 换版本以后看一眼打包日志里的「海克斯说明：几/几」，少了多半是游戏文件的写法变了。
- **全部是相关关系**：海克斯按对局结束时持有统计，任务型和后期海克斯受对局时长影响；装备统计也有同样的偏差。文字里不要编因果解释。

## 识别流程

代码：`vision/aram/scanner.py`。

- 选卡界面的位置是固定的：1080p 下卡宽 320、中心距 368、顶边 192、卡名中线 445，整排居中，随窗口高度缩放；三张和四张都有可能。平时只截卡名那一条（1440×36），看有没有成对的亮卡框，不到 1 毫秒，没有卡框就不读字。聊天框、商店、技能说明里也有海克斯名字，没有卡框所以不会误认。
- 每张卡的名字单独截、单独读。整张画面丢给 Windows OCR 时两个字的名字（大力、捐赠）经常被跳过；单独截出来要放大、去背景（`ink.VARIANTS`），一种读不准换下一种。用指纹判断有没有变，只重读变了的那张。
- 什么时候看（`services/aram/scan_policy.py`）：整局都看，阵亡、开局、正在选时每 0.1 秒，其余 0.3 秒。显示什么（`services/aram/card_tracker.py`）：全部认出来才推荐，有一张正在换就等，不拿剩下的凑合。
- 同一次的几张卡稀有度可以不同（有的城邦会这样），重随也可能换稀有度，不要按稀有度过滤或纠正识别结果。
- 没认出来的截图存在用户目录的 `scan-debug/`，校准位置以真实截图为准，测试用 `tests/vision/screens.py` 现画的界面。
- 改了 `vision/` 后把分支命名为 `feat/scan…` 推送，`识别检查` 会在 Windows 上用真的 OCR 测一遍 238 个名字。

## 完整出装

代码：`engine/aram/items.py`。

`hero_items.json` 是对局结束时持有某件传说装备的局数，胜率只和本英雄其他成装比（向成装平均收缩），候选至少 3% 的对局做过；鞋从 `hero_item_holdings.json` 里挑，按最常做的排。当使用 ARAMKit 统计包时：

- **默认出装严格使用 `items.filtered`**：16.24 全量核对确认 `items.filtered` 剔除的 1,623 条商店装 100% 带 `augmentSpecific` 标签（86 张海克斯专属装）+ 4 件 `conditional` 特殊装，没有误伤正常核心装；同时 `items.unfiltered` 的 `augmentSpecific`（`n >= 1000, pick >= 15%, synergyDelta >= 1.5pp`）被解析进 `Dataset.augment_items`，在选到对应海克斯时显式联动提示专属核心装。
- **4–6 件与鞋按流派优先**：优先读取当前三件套路线的 `route.later_items`（`n >= 300, share >= 0.5%`）与剔除 `id = 0`（局末无鞋）后的 `route.boots`，避免多流派英雄被跨流派混池推错装；样本不足时按已购成装数向下一槽位 `slot_item_stats` 回退。常见鞋之间胜率差 `>= 2.0pp` 时标出最优鞋。
- **技能主加点**：解析 `skills`，主选之外若存在 `n >= 1000`、占比 `>= 10%` 且胜率高 `>= 1.5pp` 的备选加点，在出装页与游戏内面板一行标出。
- **敌方针对装**：`linkage.py` 的威胁权重与 `balance.modifiers` 换算系数属于无明细对局时的启发式经验值，与统计胜率严格隔离；针对装最多标注并前置 2 件不同维度装备，用典型阵容单元测试回归守住行为。

开局先买什么（`first_buys`）只按第一件装备的合成关系和身上的钱算：统计里没有出门装，不要写成「胜率高」。

## 自己的海斗对局

代码：`data/aram/my_games.py`、`engine/aram/my_record.py`、`services/aram/my_record.py`。

- 用到的接口只有三个，都只查登录的账号自己：`/lol-summoner/v1/current-summoner`、`/lol-match-history/v1/products/lol/<自己的 puuid>/matches`；列表里没带海克斯时，再查 `/lol-match-history/v1/games/<自己打过的那一局>`，里面有十个人，只取自己的，别人的读到就丢。
- 国服客户端不管要第几页，给的都是最近一二十局（github.com/Lks7/haikesi 在国服真机上试过，见过 6 局，也见过 21 局），所以攒在本机的 `aram-record.json` 里。刚打完的那一局要过几秒到几十秒才出现。
- 连上客户端读一次，每打完一局海斗读一次，没出现就隔一会儿再看，最多四次。不要改成定时读，也不要每次打开页面就读。
- 一个人的对局很少，20 局的胜率光靠运气就能上下差 22 个百分点：只列局数和胜率，不评档位、不用红绿色，不到 20 局的写成灰色。海克斯和「同样的英雄拿它」大家的胜率比，不和它的总胜率比。
- 海克斯编号和我们的数据是同一套（2026-12-24 和客户端的名单对过，237 个编号、名字都一样）。

## 选人、选海克斯、出装的建议

代码：`services/aram/coach.py`，算法在 `engine/aram/`。

- 一局从选人到出装的进展都在 `Coach` 里：现在的英雄、第几轮海克斯、拿过哪几张、正摆着的几张。算出建议就发信号，页面（`ui/pages/aram/`）和叠在游戏上的面板（`ui/ingame/aram/`）各自接，互相不知道对方。
- 选人的建议只在选人阶段算，进了游戏以后页面上留着最后一次的；换了一份数据时才重新算。

## 自动接受和替补席

- **自动接受**（`services/game_watcher.py`，默认开启）：找到对局直接接受，不要再加倒数小窗，会挡画面。自己点过接受或拒绝的，以自己点的为准。
- **替补席秒换**（`services/aram/bench.py`、`ui/pages/aram/bench.py`）：选人时点一下就发换人请求，不用等客户端界面上的三秒冷却；没换到会接着试几秒，换到、取消、不在替补席上了就停，一次最多试 40 次。

## 队友和对手的战绩

代码：`game/lcu/seats.py`、`data/aram/players.py`、`engine/aram/players.py`、`services/aram/players.py`。

- 是谁：选人时看选人会话的 `myTeam`（只有队友，看不到对面），进了加载界面看 `/lol-gameflow/v1/session` 的 `teamOne`、`teamTwo`。刚进去时可能还不全，所以加载时每次都读，游戏里的接口有回应以后就不读了。
- 每个人两个请求：`/lol-summoner/v2/summoners/puuid/<编号>`（名字、公不公开）、`/lol-match-history/v1/products/lol/<编号>/matches?begIndex=0&endIndex=19`。没查到隔 3 秒、8 秒再试，之后写「没查到」。
- 有海斗就只数海斗，一局都没有才数别的模式，并且写明。十几局的胜率光靠运气能差二三十个百分点，页面上写清楚这一点，不用红绿色。
- 加载界面的面板只放在十张卡的两边（`ui/ingame/aram/loading.py`）。卡片总宽按窗口高度的 1.2 倍估的，**还没有在真机上核对**。

## 赛后小结

代码：`data/aram/post_game.py`、`engine/aram/post_game.py`、`engine/aram/usual.py`、`services/aram/post_game.py`。

- 用到的接口：打的时候从 `/lol-gameflow/v1/session` 记下这一局的编号；打完先看 `/lol-end-of-game/v1/eog-stats-block`（结算画面的数据，几秒就有，离开结算画面就没了），编号对不上的不要；没有的话查 `/lol-match-history/v1/games/<这一局>`。没拿到就隔一会儿再看，两分多钟后停。
- 两种原文读出来是一样的，分也一样，所以只有结算画面才有的「给队友的治疗、护盾」没有用。别的工具说结算画面的字段换过名字：读不到的会全是 0，那样就当没读到，改查战绩。**还没有在国服真机上试过。**
- 怎么评、为什么这样评写在 `engine/aram/post_game.py` 开头。平时的样子是用 1069 局公开的海斗对局量的（韩服 700 局来自 github.com/proto123-hub/mayhem-tracker，拉美服 369 局来自 github.com/Kytope/YugoTracker），只提交平均数，对局和名字不提交。用一个服量、评另一个服，结果差不多。
- 和 WeGame 对过：github.com/sunerpy/winer（MIT）公开了 155 局 WeGame 评过分的国服海斗，里面没有出装和减免，按英雄平时的补上，能评 152 局。赢的一方分最高的，74% 就是 WeGame 的 MVP；只看谁伤害高是 55%，只看 KDA 是 48%。
- 改了权重以后跑 `tools/measure_usual.py`（不加 `--write`）：三种出装、各个英雄被评成 C 和坑的比例不要差太多；`STEP`、`ZERO` 按它写出来的波动和平均改，让平均还是 6 分。

## 快捷发话

代码：`services/quick_chat.py`（默认开启）、`system/chat_keys.py`、`system/typist.py`。

- 对局里用 `system/typist.py` 打进聊天框，选人时走客户端的聊天接口；松开一次发一句。开启「所有人互动」时，对局中面板左右分栏：左栏发给队友，右栏自动加 `/all ` 通过同一条 `Enter → Unicode → Enter` 链路发给所有人（不额外按 Shift，避免中文输入法切中英文）；选人时自动收成单栏。
- 游戏的聊天框不能粘贴，只能用 `SendInput` 送字：回车打开、整句话一次送进去、再回车。中文、标点、表情都试过。
- **登记热键在国服的游戏里收不到**：第一版按住 `~` 再按数字，靠 `RegisterHotKey`，作者在真机上按了没有反应。登记时不报错，游戏在最前面时却一次通知都没有。另外两个在国服用的工具也碰到了：github.com/sunerpy/winer 三局里一次都没收到（管理员身份也一样），github.com/chenkaifu3/hexbox-lite 改成了问按键状态。多半是游戏的原始输入带了 `RIDEV_NOHOTKEYS`，`tests/system/test_keys_on_windows.py` 用它重现了同样的现象。`Ctrl+Alt+B`、`Ctrl+Alt+H` 是同一个原因，一起改了。
- 所以现在每 0.02 秒问一次按键状态（`GetAsyncKeyState`，OBS 的热键也是这么做的）。这样截不住按键，按的键游戏照样收得到：按住的键要挑游戏里没用到的（F6 到 F8、鼠标侧键），也不能再按数字来挑，按 1 会用掉一号格的装备，改成鼠标指着哪句、松开就发哪句。
- 打开聊天框以后等 0.15 秒再送字、送完等 0.08 秒再按回车，照 winer 在国服真机上试通的来。第一版只等 0.06 秒。
- 两句之间原来至少隔 2 秒，v0.24 里有。作者 2026-12-24 用过以后要求去掉：他打字就是很快。不要再加回来。现在一句接一句，按顺序打，中间只留 0.15 秒等聊天框收起来（winer 留 0.6 秒，League Akari 默认 0.065 秒）：还没收好就按回车，下一句的字会按进游戏里，放出技能。
- 游戏是管理员身份、助手不是的时候，问按键一直是「没按」，打的字也被悄悄丢掉（`Ctrl+Alt+B` 这些热键也一样）。所以国服要用管理员身份打开助手，设置里有按钮，刚进游戏时也会在画面上提醒一次。这些是在 Windows 测试机上真的按出来的，见 `tests/system/test_chat_on_windows.py`。
- 作者说没反应时，先看设置里「最近一次」那一行，看得出卡在哪一步：没收到按键、没挑、没打进去。
- 用管理员身份重新打开时，先让出「只能开一个」的位置，下载好的新版本这次先不装。
