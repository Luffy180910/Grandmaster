"""海克斯说明：把游戏文件里的文字和数字拼成一段话。文件是编的，写法照真的。"""

import pytest

from grandmaster.data.aram.augment_texts import name_hash, read_texts

RANGED = "{e9a3c91d}"  # 远程要打折的公式


def part(kind, **fields):
    return {"__type": f"{kind}CalculationPart", **fields}


def formula(*parts, kind="GameCalculation", **fields):
    return {"__type": kind, "mFormulaParts": list(parts), **fields}


NUMBER, AP, BONUS_AD = part("Number", mNumber=0.25), part("StatByCoefficient", mCoefficient=0.3), \
    part("StatByNamedDataValue", mStat=2, mStatFormula=2, mDataValue="Ratio")
LEVELS = part("ByCharLevelInterpolation", mStartValue=10.0, mEndValue=30.0)


def write(detail, card="卡片上那段。", values=None, formulas=None, strings=None, quest=(), **spell):
    """拼一个海克斯。返回说明，和详细说明用不了的原因。"""
    values = {"Ratio": 0.07000000029802322, "Time": 3.0, **(values or {})}
    spell |= {"DataValues": [{"name": k, "values": v if isinstance(v, list) else [v] * 7} for k, v in values.items()],
              "mSpellCalculations": formulas or {}}
    mode = {"Spells/A": {"mSpell": spell}, "Quests/A": {"__type": "ModesQuestData", "Milestones": list(quest)},
            "{0a1b2c3d}": {"__type": "AugmentData", "AugmentPlatformId": 7, "RootSpell": "Spells/A", "QuestData": {"Quest": "Quests/A"},
                           "DescriptionTra": "A_Card", "AugmentTooltipTra": "A_Detail"}}
    texts = read_texts(mode, {"a_card": card, "a_detail": detail, **(strings or {})}, [7])
    return texts.found.get(7), texts.brief.get(7) or texts.missing.get(7)


def test_numbers_and_quests():
    assert name_hash("MilestoneValue") == "{7fec0982}"  # 真的文件里就是这么写的
    assert write("获得@Ratio*100@%攻击力，持续@Time@秒。") == ("获得7%攻击力，持续3秒。", None)
    assert write("获得@Calc_AP@法术强度。", formulas={name_hash("Calc_AP"): formula(LEVELS)})[0] == "获得10~30（随等级）法术强度。"
    goals = [{"{7fec0982}": 50.0}, {"{7fec0982}": 250.0}]
    assert write("命中@QuestRequirement@次。", quest=goals)[0] == "命中50/250次。"


@pytest.mark.parametrize("calc, text", [
    (formula(LEVELS, BONUS_AD, AP), "造成10~30（随等级，+7%额外攻击力，+30%法术强度）伤害"),
    (formula(NUMBER, part("StatByCoefficient", mCoefficient=0.00045), mDisplayAsPercent=True), "造成25%（每100法术强度+4.5%）伤害"),
    (formula(part("Number", mNumber=75.0), kind=RANGED, mRangedMultiplier=part("Number", mNumber=0.667)), "造成75（远程50）伤害"),
    (formula(LEVELS, kind=RANGED, mRangedMultiplier=part("Number", mNumber=0.5)), "造成10~30（随等级，远程只有50%）伤害"),
    (formula(NUMBER, mMultiplier=part("Number", mNumber=100.0)), "造成25伤害"),
    (formula(AP), "造成相当于30%法术强度的伤害"),
    (formula(part("StatByCoefficient", mStat=8, mCoefficient=3.0)), "造成暴击几率×3伤害"),
    (formula(part("ByCharLevelBreakpoints", mLevel1Value=2.0, mBreakpoints=[{"__type": "Breakpoint", "mAdditionalBonusAtThisLevel": 1.0}])),
     "造成2~3（随等级）伤害"),
])
def test_formulas(calc, text):
    assert write("造成@Damage@伤害", formulas={"Damage": calc}) == (text, None)


@pytest.mark.parametrize("detail, more", [
    ("获得@f1@攻击力。", {}),  # 对局里才有的数，夹在正文里
    ("获得@Nothing@攻击力。", {}),
    ("获得@Rank@攻击力。", {"values": {"Rank": [1.0, 1.0, 2.0]}}),  # 每一级不同，不知道用哪个
    ("获得@Zero@攻击力。", {"values": {"Zero": 0.0}}),
    ("持续@Time@秒。", {"DataValuesModeOverride": {"KIWI": {"SpellDataValues": [{"name": "Time"}]}}}),
    ("造成@X@伤害。", {"formulas": {"X": formula(part("StatByCoefficient", mStat=99, mCoefficient=1.0))}}),
    ("造成@X@伤害。", {"formulas": {"X": formula(part("BuffCounter"))}}),
    ("造成@X@伤害。", {"formulas": {"X": formula(NUMBER, mSomethingNew=2.0)}}),
    ("造成@X@伤害。", {"formulas": {"X": formula(NUMBER, kind="GameCalculationConditional")}}),
    ("{{No_Such_Text}}", {}),
])
def test_card_text_when_a_number_is_uncertain(detail, more):
    text, why = write(detail, **more)
    assert text == "卡片上那段。" and why
    assert write(detail, card=detail, **more)[0] is None  # 两段都不行：不要，不拿半截的凑数


def test_arena_numbers_are_ignored():
    arena = {"cherry": {"SpellDataValues": [{"name": "Time", "values": [9.0]}]}}
    assert write("持续@Time@秒。", DataValuesModeOverride=arena)[0] == "持续3秒。"


def test_layout():
    strings = {"spellname": "<font>@SpellName@</font>", "hit": "%i:OnHit%<OnHit>攻击特效</OnHit>"}
    detail = ("<active>自动施放</active><br>用【{{SpellName}}】技能造成{{ Hit }}，法力值转化<br>为<scaleAP>法术强度</scaleAP> (阵亡时重置)。"
              "<br><br><rules>已造成的伤害：@f1.0@</rules><br>获得<gold>%i:goldCoins% @Time@</gold>。<br><flavorText>好耶！</flavorText>")
    assert write(detail, strings=strings)[0] == "自动施放\n用指定技能造成攻击特效，法力值转化为法术强度（阵亡时重置）。\n获得3金币。"
