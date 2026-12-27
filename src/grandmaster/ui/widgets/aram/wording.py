"""把大乱斗的数字和建议写成给玩家看的话。不依赖 Qt。"""

from __future__ import annotations

from grandmaster.engine.aram import CardAdvice, SelectionAdvice
from grandmaster.engine.aram.post_game import (
    AWAY,
    BRAVE,
    CARRY,
    CONTROL,
    DAMAGE,
    DEATHS,
    FIGHTS,
    HEAL,
    LUCKY,
    SOAK,
    WEAK,
)


def augment_tip(name: str, text: str, *facts: str) -> str:
    """悬停在一个海克斯上：名字和效果在前，空一行再写数字。没有说明的只写数字；卡片上已经写着名字的不用给。"""
    head, rest = ("\n".join(filter(None, part)) for part in ((name, text), facts))
    return (f"{head}\n\n{rest}" if text else f"{head}\n{rest}").strip()


def reroll_text(advice, bold: bool = False) -> str:
    """掷骰子的期望，写成一句人话。换得回来和换不回来差不多时只说一个数。"""
    gain, mean = (f"{v:+.1f}%" for v in (advice.reroll_gain_pp, advice.reroll_mean_pp))
    if bold:
        gain, mean = f"<b>{gain}</b>", f"<b>{mean}</b>"
    text = f"掷一次骰子，胜率平均变化 {gain}。新英雄更差时，可以从替补席把旧英雄换回来"
    if abs(advice.reroll_gain_pp - advice.reroll_mean_pp) < 0.15:
        return text + "。"
    return text + f"；要是旧英雄被别人拿走，平均是 {mean}。"


def band_text(gap) -> str:
    """分段对比的短句：高分段和娱乐局谁用得更好、差多少。"""
    return f"{'高分段' if gap.favors_high else '娱乐局'}用得更好（差 {abs(gap.gap_pp):.1f}%）"


def round_text(advice: SelectionAdvice) -> str:
    """「按第 2 轮会出的卡算重随」；不知道第几轮时为空。"""
    return f"按第 {advice.round_no} 轮会出的卡算重随" if advice.round_no else ""


def mixed_text(advice: SelectionAdvice) -> str:
    """几张卡稀有度不同时，说明为什么不能直接比胜率。"""
    if not advice.mixed:
        return ""
    if len({c.score.augment.rarity for c in advice.cards}) < 2:
        return "这一局的卡会混着稀有度出，重随也可能换成别的稀有度"
    return "几张卡稀有度不同，胜率不能直接比，已经按稀有度折算（估计值）"


def edge_text(card: CardAdvice) -> str:
    """「棱彩多算 1.9%」；不用折算时为空。"""
    return f"{card.score.augment.rarity_label}多算 {card.edge_pp:.1f}%" if card.edge_pp >= 0.05 else ""


# ---------------------------------------------------------------------- 队友和对手
PLAYER_STATES = {"reading": "正在查", "private": "战绩不公开", "failed": "没查到", "hidden": "隐藏了名字",
                 "nobody": "电脑，或者隐藏了名字"}


def player_text(row) -> str:
    """名字；不知道名字时写现在是什么情况。"""
    return row.name or PLAYER_STATES.get(row.state) or "没有名字"


def record_text(row, short: bool = False) -> str:
    """「海斗 14 局 9 胜」。没有战绩时写原因；名字那里已经写了的不重复。"""
    if row.state != "done":
        return PLAYER_STATES[row.state] if row.name else ""
    f = row.form
    if f is None:
        return "最近没有对局"
    mode = "海斗" if f.mayhem else "其他模式" if short else "没打海斗，其他模式"
    return f"{mode} {f.games} 局 {f.wins} 胜"


def kda_text(form) -> str:
    return "场均 " + " / ".join(f"{v:.1f}" for v in form.kda)


def champion_record_text(form, hero: str) -> str:
    """「用寒冰 3 局 2 胜」；最近没用过这个英雄、还不知道用什么英雄时为空。"""
    return f"用{hero} {form.on_games} 局 {form.on_wins} 胜" if hero and form.on_games else ""


# ---------------------------------------------------------------------- 赛后小结
MARKS = {CARRY: "C", BRAVE: "尽力", WEAK: "坑", LUCKY: "躺赢", AWAY: "挂机"}
SAYINGS = {  # 这一项好、差各怎么说：光看数字就看得出来的，和要跟别人比才看得出来的
    DAMAGE: ("伤害占全队 {}", "伤害只占全队 {}", "伤害比别的{}高", "伤害比别的{}低"),
    SOAK: ("承伤占全队 {}", "承伤只占全队 {}", "承伤比别的{}高", "承伤比别的{}低"),
    DEATHS: ("只死了 {} 次", "死了 {} 次", "死得比别的{}少", "死得比别的{}多"),
    HEAL: ("治疗占全队 {}", "治疗只占全队 {}", "治疗比别的{}多", "治疗比别的{}少"),
    CONTROL: ("控制占全队 {}", "控制只占全队 {}", "控制比别的{}多", "控制比别的{}少"),
    FIGHTS: ("参与了 {} 的击杀", "只参与了 {} 的击杀", "参团比别的{}多", "参团比别的{}少"),
}


def reason_text(reason, hero: str) -> str:
    """「伤害占全队 34%，全场最高」「参团比别的璐璐少」。"""
    text = SAYINGS[reason.measure][(0 if reason.plain else 2) + (not reason.good)]
    if not reason.plain:
        return text.format(hero)
    if reason.measure == DEATHS:
        return "一次没死" if not reason.value else text.format(f"{reason.value:.0f}") + ("，全场最多" * (reason.most and not reason.good))
    return text.format(f"{reason.value:.0%}") + "，全场最高" * (reason.most and reason.good)


def reasons_text(grade, hero: str) -> str:
    """一两句话说为什么是这个分。太长时去掉「全场最高」这类补充。"""
    hero = hero.split(" · ")[0]  # 「烈娜塔 · 戈拉斯克」一行里写不下两次
    said = ["拿过五杀"] * grade.fighter.penta + [reason_text(r, hero) for r in grade.reasons]
    if len("；".join(said)) > 26:
        said = [text.split("，")[0] for text in said]
    return "；".join(said) or f"和别的{hero}差不多"


def review_text(review, name) -> str:
    """最上面那句话。name：由英雄编号得到名字。"""
    def who(*marks: str) -> str:
        return "、".join("你" if g.fighter.me else name(g.fighter.champion) for g in review.marked(*marks))

    carry, weak = who(CARRY), who(WEAK)
    if not carry and not weak:
        return "十个人打得差不多"
    return (f"C 的是{carry}" if carry else "没人特别 C") + (f"，坑的是{weak}" if weak else "，没人特别坑")


def standing_text(review) -> str:
    """「赢了，你 7.6 分，十个人里排第 3」。"""
    place, mine = next((i, g) for i, g in enumerate(review.grades, 1) if g.fighter.me)
    return f"{'赢了' if review.battle.won else '输了'}，你 {mine.score:.1f} 分，全场第 {place}"


def average_text(side) -> str:
    return f"平均 {sum(g.score for g in side) / len(side):.1f} 分"
