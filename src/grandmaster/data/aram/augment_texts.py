"""海克斯的中文说明。

统计数据里只有名字和稀有度，说明要从游戏文件里拼。打包时从 CommunityDragon（游戏文件的公开镜像）取两份，
拼好存成 ``augment_texts.json`` 放进安装包（``packaging/bundle_data.py``），程序里只读拼好的：

- ``MODE_FILE``：每个海克斯用哪段文字、对应哪个技能、任务要做几次，数字和公式都在技能里；
- ``STRINGS_FILE``：国服客户端的全部中文文字。

每个海克斯有两段：选到以后看的详细说明，和卡片上那段。详细的写了具体数字，优先用；拼不出来时用卡片上那段。

文字里的数字是占位的（``@Damage@``），按名字去技能里找。近战和远程不同、随等级或属性变的，写成「150（远程100）」、
「10~30（随等级，+7%额外攻击力）」。**有一个数拿不准，那一段就不用**：少个数或者填错的说明比没有更误事。

内容归 Riot Games 所有，只放进安装包，不提交到仓库。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

MODE_FILE = "maps/modespecificdata/kiwi.bin.json"
STRINGS_FILE = "zh_cn/data/menu/en_us/lol.stringtable.json"

# （属性编号，算法）→ 叫法，算法 0 是总的、2 是额外的。只写对着游戏文字确认过的；没写的不猜，那段说明就不用
STATS = {
    (0, 0): "法术强度",
    (1, 0): "护甲", (1, 2): "额外护甲",
    (2, 0): "攻击力", (2, 2): "额外攻击力",
    (6, 0): "魔法抗性", (6, 2): "额外魔法抗性",
    (7, 0): "移动速度",
    (8, 0): "暴击几率",
    (11, 0): "技能急速",
    (12, 0): "最大生命值", (12, 2): "额外生命值",
    (34, 0): "治疗和护盾强度",
}
SHARES = {"暴击几率", "治疗和护盾强度"}  # 本身就是百分数的属性
MANA = "最大法力值"
OWN_SPELL = "指定技能"  # 选到时才知道是英雄的哪个技能，游戏里会换成技能名


class Unreadable(ValueError):
    """有个数拿不准，这段说明不用了。"""


def name_hash(name: str) -> str:
    """游戏文件里的名字只存了哈希（小写以后的 FNV-1a）。站点认得的换回了名字，不认得的留着 ``{1a2b3c4d}``，所以一律按哈希比。"""
    if name.startswith("{"):
        return name
    value = 0x811C9DC5
    for byte in name.lower().encode():
        value = (value ^ byte) * 0x01000193 & 0xFFFFFFFF
    return f"{{{value:08x}}}"


PARTS = {name_hash(name): name for name in (
    "NumberCalculationPart", "NamedDataValueCalculationPart",
    "ByCharLevelInterpolationCalculationPart", "ByCharLevelBreakpointsCalculationPart",
    "StatByCoefficientCalculationPart", "StatByNamedDataValueCalculationPart",
    "AbilityResourceByCoefficientCalculationPart", "AbilityResourceByNamedDataValueCalculationPart",
)}
# 整条公式的类型：普通的，和远程要打折的（后一个还不知道原名）
FORMULAS = {name_hash("GameCalculation"), "{e9a3c91d}"}
# 只管显示成什么样，或者只管 18 级以后的，不影响要写的数
COSMETIC = {"__type", "mSimpleTooltipCalculationDisplay", "mExpandedTooltipCalculationDisplay", "tooltipOnly", "ResultModifier",
            "mPrecision", "DamageType", "mScalePastDefaultMaxLevel"}


@dataclass(frozen=True)
class Amount:
    """一个数：1 级和 18 级时各是多少，再按哪些属性加（系数，属性）。"""

    low: float = 0.0
    high: float = 0.0
    scaling: tuple[tuple[float, str], ...] = ()

    def __add__(self, other: Amount) -> Amount:
        return Amount(self.low + other.low, self.high + other.high, self.scaling + other.scaling)

    def __mul__(self, k: float) -> Amount:
        return Amount(self.low * k, self.high * k, tuple((c * k, stat) for c, stat in self.scaling))


class Spell:
    """海克斯对应的那个技能，按名字查里面的数字。"""

    def __init__(self, raw: Mapping[str, Any], goals: Iterable[float] = ()) -> None:
        self.values = {name_hash(v["name"]): v.get("values") for v in raw.get("DataValues") or ()}
        for mode, changed in (raw.get("DataValuesModeOverride") or {}).items():
            if mode.lower() != "cherry":  # 斗魂竞技场的另一套数，和海斗无关；别的模式改过的，说不准海斗用哪个，当作没有
                for v in changed["SpellDataValues"]:
                    self.values.pop(name_hash(v["name"]), None)
        self.formulas = {name_hash(name): f for name, f in (raw.get("mSpellCalculations") or {}).items()}
        self.goals = tuple(goals)  # 任务每一档要做几次

    def fill(self, name: str, percent: bool = False) -> str:
        """``@名字@`` 换成数字。名字后面可以带倍数（``HealRatio*100``）；percent：后面跟着百分号。"""
        name, _, factor = name.partition("*")
        times = float(factor or 1)
        if self.goals and name.lower() == "questrequirement":
            return "/".join(_number(goal) for goal in self.goals)
        formula = self.formulas.get(name_hash(name))
        if formula is None:
            value = self._value(name)
            return _show(Amount(value, value) * times, percent)
        _known(formula, "mFormulaParts", "mMultiplier", "mRangedMultiplier", "mDisplayAsPercent")
        if name_hash(formula["__type"]) not in FORMULAS:
            raise Unreadable(f"不认识的公式 {formula['__type']}")
        amount = sum((self._part(p) for p in formula["mFormulaParts"]), Amount()) * times
        if "mMultiplier" in formula:
            amount *= self._constant(formula["mMultiplier"])
        if formula.get("mDisplayAsPercent"):
            amount, percent = amount * 100, True
        far = formula.get("mRangedMultiplier")
        return _show(amount, percent, None if far is None else self._constant(far))

    def _value(self, name: str) -> float:
        ranks = self.values.get(name_hash(name))
        if not ranks or len(set(ranks)) > 1:  # 海斗的海克斯不升级，每一级都一样；不一样就不知道该用哪个
            raise Unreadable(f"{name} 没有固定的值")
        return float(ranks[0])

    def _constant(self, part: Mapping[str, Any]) -> float:
        amount = self._part(part)
        if amount.scaling or amount.low != amount.high:
            raise Unreadable("倍数不是固定的")
        return amount.low

    def _part(self, p: Mapping[str, Any]) -> Amount:
        match PARTS.get(name_hash(p["__type"])):
            case "NumberCalculationPart":
                _known(p, "mNumber")
                return Amount(p["mNumber"], p["mNumber"])
            case "NamedDataValueCalculationPart":
                _known(p, "mDataValue")
                value = self._value(p["mDataValue"])
                return Amount(value, value)
            case "ByCharLevelInterpolationCalculationPart":
                _known(p, "mStartValue", "mEndValue")
                return Amount(p.get("mStartValue", 0.0), p["mEndValue"])
            case "ByCharLevelBreakpointsCalculationPart":
                _known(p, "mLevel1Value", "mBreakpoints")
                steps = p["mBreakpoints"]
                for step in steps:
                    _known(step, "mLevel", "mAdditionalBonusAtThisLevel")
                low = p.get("mLevel1Value", 0.0)
                return Amount(low, low + sum(step["mAdditionalBonusAtThisLevel"] for step in steps))
            case "StatByCoefficientCalculationPart":
                _known(p, "mStat", "mStatFormula", "mCoefficient")
                return Amount(scaling=((p["mCoefficient"], _stat(p)),))
            case "StatByNamedDataValueCalculationPart":
                _known(p, "mStat", "mStatFormula", "mDataValue")
                return Amount(scaling=((self._value(p["mDataValue"]), _stat(p)),))
            case "AbilityResourceByCoefficientCalculationPart":
                _known(p, "mCoefficient")
                return Amount(scaling=((p["mCoefficient"], MANA),))
            case "AbilityResourceByNamedDataValueCalculationPart":
                _known(p, "DataValue")
                return Amount(scaling=((self._value(p["DataValue"]), MANA),))
        raise Unreadable(f"不认识的算法 {p['__type']}")


def _known(raw: Mapping[str, Any], *fields: str) -> None:
    """有不认识的字段就不算了，它可能会改变结果。"""
    if extra := raw.keys() - COSMETIC - set(fields):
        raise Unreadable(f"{raw.get('__type')} 里有不认识的 {'、'.join(sorted(extra))}")


def _stat(part: Mapping[str, Any]) -> str:
    key = (part.get("mStat", 0), part.get("mStatFormula", 0))
    if key not in STATS:
        raise Unreadable(f"不认识的属性 {key}")
    return STATS[key]


# ---------------------------------------------------------------------- 写成文字
def _number(value: float) -> str:
    """用最少的小数位，误差不超过千分之一：0.20000000298 是 0.2，150 × 0.667 是 100。"""
    short = value
    for digits in range(4):
        short = round(value, digits)
        if abs(short - value) <= abs(value) / 1000:
            break
    return f"{short:.10g}"


def _show(amount: Amount, percent: bool, far: float | None = None) -> str:
    main, notes = _phrase(amount, percent)
    if far is not None:
        notes = [*notes, f"远程只有{_number(far * 100)}%"] if notes else [f"远程{_phrase(amount * far, percent)[0]}"]
    text = main + (f"（{'，'.join(notes)}）" if notes else "")
    # 只按属性算的，后面多半直接跟着名词：「获得30%法术强度技能急速」要说成「获得相当于30%法术强度的技能急速」
    return f"相当于{text}的" if main.endswith(tuple(STATS.values()) + (MANA,)) else text


def _phrase(amount: Amount, percent: bool) -> tuple[str, list[str]]:
    """主要的数字，和括号里要补充的。"""
    unit = "%" if percent else ""
    more = []
    for k, stat in amount.scaling:
        if stat in SHARES:  # 两边都是百分数时才能写成百分之几，不然写成乘多少
            more.append(f"+{_number(k)}%{stat}" if percent else f"+{stat}×{_number(k)}")
        elif percent:  # 加的是百分点，例如每 100 法术强度加 4.5%
            more.append(f"每100{stat}+{_number(k * 100)}%")
        else:
            more.append(f"+{_number(k * 100)}%{stat}")
    if amount.low != amount.high:
        return f"{_number(amount.low)}{unit}~{_number(amount.high)}{unit}", ["随等级", *more]
    if amount.low:
        return _number(amount.low) + unit, more
    if not more:
        raise Unreadable("算出来是 0")
    return more[0].replace("+", ""), more[1:]


# ---------------------------------------------------------------------- 拼出整段
def _expand(text: str, strings: Mapping[str, str], depth: int = 0) -> str:
    """``{{名字}}`` 换成它指的那段文字，会套好几层。"""
    if depth > 5:
        raise Unreadable("文字套得太深")

    def one(m: re.Match[str]) -> str:
        found = strings.get(m[1].lower())
        if found is None:
            raise Unreadable(f"没有 {m[1]} 这段文字")
        return _expand(found, strings, depth + 1)

    # 「强化版技能获得【技能名】20技能急速」是翻译时语序乱了，去掉名字才通
    text = re.sub(r"(?<=技能获得)\{\{\s*SpellName\s*\}\}", "", text, flags=re.I)
    text = re.sub(r"【?\{\{\s*SpellName(?:Only)?\s*\}\}】?(?:技能)?", OWN_SPELL, text, flags=re.I)
    return re.sub(r"\{\{\s*([^{}]+?)\s*\}\}", one, text)


BREAK = re.compile(r"<(?:br|li)\s*/?>", re.I)
COUNTER = re.compile(r"[^：:。，]{1,24}[：:]@f[\d.]+(?:\*\d+)?@[^：:。，]{0,6}。?")  # 「已造成的伤害：@f1@」，对局里才有数
TITLE = re.compile(r"\s*(?:<\w[^<>]*>\s*)+[^<>]*(?:</[^<>]*>\s*)+")  # 整行是一个标签


def _plain(raw: str) -> str:
    """去掉标签，和中文旁边的空格。"""
    return re.sub(r"(?<![A-Za-z0-9]) +| +(?![A-Za-z0-9])", "", re.sub(r"<[^<>]*>", "", raw).strip())


def _render(text: str, spell: Spell, strings: Mapping[str, str]) -> str:
    text = _expand(text, strings)
    text = re.sub(r"<flavorText>.*?</flavorText>", "", text, flags=re.I | re.S)  # 俏皮话
    text = re.sub(r"%i:goldCoins%\s*(@[^@]+@)(?!金币)", r"\1金币", text, flags=re.I)  # 有的只画了金币图标，没写字
    text = re.sub(r"%i:\w+%", "", text)  # 其他小图标旁边都写着字
    lines: list[str] = []
    unfinished = False
    for raw in BREAK.split(text):
        if COUNTER.fullmatch(_plain(raw)):
            continue
        raw = re.sub(r"@([^@]+)@(%?)", lambda m: spell.fill(m[1], bool(m[2])), raw)
        line = re.sub(r"\(([^()]*)\)", r"（\1）", _plain(raw))
        line = re.sub(r"(相当于|低于)相当于", r"\1", line).replace("的的", "的")
        if left := re.search(r"[@{}<>]", line):
            raise Unreadable(f"还剩下没换掉的 {left[0]}")
        if line and unfinished:  # 游戏里为了排版会在半句话中间换行，接回去
            lines[-1] += line
        elif line:
            lines.append(line)
        unfinished = bool(re.search(r"[\u4e00-\u9fff]$", line)) and not TITLE.fullmatch(raw)
    if not lines:
        raise Unreadable("是空的")
    return "\n".join(lines)


@dataclass(frozen=True)
class Texts:
    found: dict[int, str]  # 编号 → 说明
    brief: dict[int, str]  # 只有卡片上那段的：编号 → 详细说明为什么用不了
    missing: dict[int, str]  # 两段都拼不出来的：编号 → 为什么


def read_texts(mode: Mapping[str, Any], strings: Mapping[str, str], ids: Iterable[int]) -> Texts:
    rows = {v.get("AugmentPlatformId"): v for v in mode.values()
            if isinstance(v, Mapping) and v.get("__type") == "AugmentData"}
    texts = Texts({}, {}, {})
    for i in ids:
        why = ""
        for field in ("AugmentTooltipTra", "DescriptionTra"):
            try:
                row = rows[i]
                quest = mode.get(row.get("QuestData", {}).get("Quest"), {})
                goals = [v for stage in quest.get("Milestones", ()) for k, v in stage.items()
                         if name_hash(k) == name_hash("MilestoneValue")]
                texts.found[i] = _render(strings[row[field].lower()], Spell(mode[row["RootSpell"]]["mSpell"], goals), strings)
                break
            except Unreadable as exc:
                why = why or str(exc)
            except (LookupError, TypeError, AttributeError, ValueError) as exc:  # 文件的写法变了
                why = why or f"{type(exc).__name__} {exc}"
        if why:
            (texts.brief if i in texts.found else texts.missing)[i] = why
    return texts
