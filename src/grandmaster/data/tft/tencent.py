"""解析国服官网资料站的静态文件，整理成 :class:`Catalog`。

文件格式没有公开说明，随时可能变，所以分两种情况处理：

- 整个文件读不懂、赛季对不上、条目少得离谱 → 抛 :class:`FormatError`，调用方继续用旧资料；
- 个别条目缺字段 → 跳过这一条，写进 ``Catalog.warnings``，不影响其他条目。
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

from grandmaster.data.tft.model import Augment, Catalog, Item, Trait, TraitLevel, Unit, UnitStats, match_key

CATALOG_FILES = ("chess", "race", "job", "equip", "hex")
# 少于这个数就当成文件不完整。S19 实际是 94 / 50 / 140 以上 / 350 以上，以前的赛季也远高于下限
MIN_ROWS = {"chess": 40, "race": 8, "job": 5, "equip": 60, "hex": 80}
IMAGE_BASE = "https://game.gtimg.cn/images/lol/act/img/tft/"

# 文字里的图标占位符 → 汉字
STAT_ICONS = {
    "scaleap": "法术强度",
    "scalead": "攻击力",
    "scaleas": "攻击速度",
    "scalearmor": "护甲",
    "scalemr": "魔抗",
    "scalehealth": "生命值",
    "scalemana": "法力值",
    "scalemanare": "法力回复",
    "scalecrit": "暴击率",
    "scalecritmult": "暴击伤害",
    "scalerange": "射程",
    "scaleda": "伤害增幅",
    "scaledr": "伤害减免",
    "scalesv": "全能吸血",
    "goldcoins": "金币",
}

EMBLEM = 5


class FormatError(ValueError):
    pass


@dataclass(frozen=True)
class Header:
    version: str
    season: str
    time: str


def _json(text: str):
    # 官方阵容的文字里有没转义的换行，strict=False 才读得进来
    return json.loads(text, strict=False)


def parse_file(text: str, name: str) -> tuple[Header, list[dict]]:
    """一个 ``*.js`` 文件 → (文件头, 条目)。内容其实是 JSON，前面可能有 ``var x =``，后面可能有分号。"""
    start = text.find("{")
    try:
        raw = _json(text[start:].rstrip().rstrip(";")) if start >= 0 else None
    except ValueError as exc:
        raise FormatError(f"{name}.js 不是有效的 JSON：{exc}") from exc
    if not isinstance(raw, dict) or "data" not in raw:
        raise FormatError(f"{name}.js 没有 data 字段")
    header = Header(*(str(raw.get(k) or "").strip() for k in ("version", "season", "time")))
    if not re.fullmatch(r"\d+(\.\d+)+", header.version) or not re.fullmatch(r"\d{4}\.S\d+", header.season, re.IGNORECASE):
        raise FormatError(f"{name}.js 的版本或赛季看不懂：{header.version!r} {header.season!r}")
    data = raw["data"]
    rows = list(data.values()) if isinstance(data, dict) else data  # hex.js 是以编号为键的对象，其他是列表
    if not isinstance(rows, list):
        raise FormatError(f"{name}.js 的 data 既不是列表也不是对象")
    rows = [r for r in rows if isinstance(r, dict)]
    if len(rows) < MIN_ROWS.get(name, 1):
        raise FormatError(f"{name}.js 只有 {len(rows)} 条，文件可能不完整")
    return header, rows


def clean_text(text: object) -> str:
    """去掉标签，图标占位符换成汉字。"""
    s = html.unescape(str(text or ""))
    s = re.sub(r"<br\s*/?>|</row>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<[^<>]*>", "", s)
    s = re.sub(r"%i:(\w+?)%", lambda m: STAT_ICONS.get(m.group(1).lower(), ""), s)
    s = re.sub(r"[ \t\u3000]+", " ", s)
    return "\n".join(line for line in (part.strip() for part in s.splitlines()) if line)


def _ids(value: object) -> tuple[str, ...]:
    """逗号分隔的编号。空的和 "0" 都表示没有。"""
    return tuple(x for x in (p.strip() for p in str(value or "").split(",")) if x and x != "0")


def _num(row: dict, key: str) -> float:
    return float(row.get(key) or 0)


def _stars(row: dict, key: str, single: str) -> tuple[float, ...]:
    values = tuple(float(x) for x in str(row.get(key) or "").split("/") if x.strip())
    return values or (_num(row, single),)


def _need(row: dict, key: str) -> str:
    value = str(row.get(key) or "").strip()
    if not value:
        raise KeyError(key)
    return value


def _image(folder: str, value: object) -> str:
    name = str(value or "").strip()
    if not name or name.startswith("http"):
        return name
    return f"{IMAGE_BASE}{folder}/{name.rsplit('/', 1)[-1]}"


def _unit(row: dict) -> Unit:
    return Unit(
        id=_need(row, "hero_EN_name"),
        planner_id=_need(row, "chessId"),
        name=_need(row, "displayName"),
        cost=int(float(_need(row, "price"))),
        traits=_ids(row.get("raceIds")) + _ids(row.get("jobIds")),
        role=str(row.get("chessRole") or ""),
        skill=str(row.get("skillName") or ""),
        skill_text=clean_text(row.get("skillIntroduce") or row.get("skillDetail")),
        stats=UnitStats(
            health=_stars(row, "lifeData", "life"),
            attack=_stars(row, "attackData", "attack"),
            armor=_num(row, "armor"),
            magic_resist=_num(row, "spellBlock"),
            attack_speed=_num(row, "attackSpeed"),
            attack_range=int(_num(row, "attackRange")),
            mana_start=_num(row, "startMagic"),
            mana_max=_num(row, "magic"),
        ),
        icon=_image("champions", row.get("name")),
    )


def _trait(kind: str) -> Callable[[dict], Trait]:
    def convert(row: dict) -> Trait:
        styles = dict(p.split(":", 1) for p in str(row.get(f"{kind}_color_list") or "").split(",") if ":" in p)
        levels = row.get("level")
        levels = levels if isinstance(levels, dict) else {}
        return Trait(
            id=_need(row, "characterid"),
            name=_need(row, "name"),
            kind=kind,
            text=clean_text(row.get("introduce")),
            levels=tuple(
                TraitLevel(int(n), re.sub(r"^\(\d+\)\s*", "", clean_text(t)), int(styles.get(n) or 0))
                for n, t in sorted(levels.items(), key=lambda kv: int(kv[0]))
            ),
            icon=_image("classes" if kind == "job" else "origins", row.get("imagePath")),
        )

    return convert


def _item(row: dict) -> Item:
    trait = (_ids(row.get("raceId")) + _ids(row.get("jobId")) + ("",))[0]
    return Item(
        id=_need(row, "englishName"),
        name=_need(row, "name"),
        # 官网把能合成的纹章归在成装里，只有不能合成的才是 5。这里统一算纹章，能不能合成看 recipe
        kind=EMBLEM if trait else int(float(_need(row, "type"))),
        text=clean_text(row.get("effect")),
        recipe=_ids(row.get("formula")),
        trait=trait,
        icon=_image("equip", row.get("imagePath")),
    )


def _augment(row: dict) -> Augment:
    return Augment(
        id=_need(row, "augments"),
        name=_need(row, "name"),
        tier=int(float(_need(row, "type"))),
        text=clean_text(row.get("description")),
        icon=_image("hex", row.get("imgUrl")),
    )


def _convert(rows: Iterable[dict], make: Callable[[dict], object], what: str, warnings: list[str]) -> dict[str, object]:
    out: dict[str, object] = {}
    skipped = 0
    rows = list(rows)
    for row in rows:
        try:
            entry = make(row)
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            skipped += 1
            label = next((str(row[k]) for k in ("displayName", "name") if row.get(k)), "?")
            warnings.append(f"{what}「{label}」跳过：{exc.__class__.__name__} {exc}")
            continue
        out.setdefault(entry.id, entry)  # type: ignore[attr-defined]
    if skipped > len(rows) * 0.2:
        raise FormatError(f"{what}有 {skipped}/{len(rows)} 条读不出来，格式可能变了：{warnings[-1]}")
    return out


def parse_catalog(files: Mapping[str, str]) -> Catalog:
    """五个资料文件的原文 → 一份资料。"""
    parsed = {name: parse_file(files[name], name) for name in CATALOG_FILES}
    header = parsed["chess"][0]
    for name, (other, _) in parsed.items():
        if (other.season, other.version) != (header.season, header.version):
            raise FormatError(f"{name}.js 是 {other.season}/{other.version}，chess.js 是 {header.season}/{header.version}，"
                              "多半是官网正在更新")
    warnings: list[str] = []
    traits = {
        **_convert(parsed["race"][1], _trait("race"), "特质", warnings),
        **_convert(parsed["job"][1], _trait("job"), "职业", warnings),
    }
    # 弈子表里混着召唤物和训练假人：没有羁绊，或者像洛的「克隆体」那样是 0 费
    chess = [r for r in parsed["chess"][1]
             if (_ids(r.get("raceIds")) or _ids(r.get("jobIds"))) and str(r.get("price") or "").strip() != "0"]
    units = _convert(chess, _unit, "弈子", warnings)
    items = _convert(parsed["equip"][1], _item, "装备", warnings)
    augments = _convert(parsed["hex"][1], _augment, "强化符文", warnings)
    for u in units.values():
        warnings += [f"弈子「{u.name}」的羁绊 {t} 不在羁绊表里" for t in u.traits if t not in traits]  # type: ignore[attr-defined]
    for i in items.values():
        warnings += [f"装备「{i.name}」的材料 {c} 不在装备表里" for c in i.recipe if c not in items]  # type: ignore[attr-defined]
    return Catalog(header.season, header.version, header.time, units, traits, items, augments,  # type: ignore[arg-type]
                   tuple(warnings))


__all__ = ["CATALOG_FILES", "FormatError", "clean_text", "match_key", "parse_catalog", "parse_file"]
