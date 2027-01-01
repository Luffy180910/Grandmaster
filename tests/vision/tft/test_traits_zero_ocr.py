"""云顶左侧羁绊栏零 OCR 图标+人数模板识别与客场归属判定测试。"""

from __future__ import annotations

from PIL import Image, ImageDraw

from grandmaster.data.tft.model import Catalog, Trait, Unit, UnitStats
from grandmaster.engine.tft.board_infer import RawSlot, infer_match, resolve_traits
from grandmaster.vision.tft import hud
from grandmaster.vision.tft.traits import TraitTemplates, detect_left_traits, read_traits_zero_ocr


def _make_icon(path, shape: str) -> None:
    im = Image.new("RGBA", (32, 32), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    if shape == "cross":
        d.rectangle((12, 4, 19, 27), fill=(255, 255, 255, 255))
        d.rectangle((4, 12, 27, 19), fill=(255, 255, 255, 255))
    elif shape == "ring":
        d.ellipse((4, 4, 27, 27), outline=(255, 255, 255, 255), width=5)
    elif shape == "triangle":
        d.polygon([(16, 4), (28, 27), (4, 27)], fill=(255, 255, 255, 255))
    elif shape == "diamond":
        d.polygon([(16, 3), (29, 16), (16, 29), (3, 16)], fill=(255, 255, 255, 255))
    im.save(path)


def _paste_digit(canvas: Image.Image, text: str, x: int, y: int) -> None:
    shapes = hud._shapes()
    cx = x
    for ch in text:
        sh = shapes[int(ch)]
        glyph = Image.frombytes("L", (hud.CELL_W, hud.CELL_H), sh).resize((12, 16), Image.BICUBIC)
        for gy in range(glyph.height):
            for gx in range(glyph.width):
                v = glyph.getpixel((gx, gy))
                if v > 40:
                    val = min(230, 30 + v)
                    canvas.putpixel((cx + gx, y + gy), (val, val, val))
        cx += 11


def _paste_trait_icon(canvas: Image.Image, icon_path, x: int, y: int, *, active: bool) -> None:
    im = Image.open(icon_path).convert("RGBA").resize((24, 24), Image.BICUBIC)
    bg = (210, 155, 55) if active else (32, 36, 42)
    fg = (18, 20, 24) if active else (210, 215, 220)
    for py in range(24):
        for px in range(24):
            a = im.getpixel((px, py))[3] / 255.0
            c = tuple(round(bg[k] * (1 - a) + fg[k] * a) for k in range(3))
            canvas.putpixel((x + px, y + py), c)


def test_zero_ocr_detects_active_inactive_and_two_digit_traits(tmp_path):
    icons = {}
    for tid, shape in (("T_Cross", "cross"), ("T_Ring", "ring"), ("T_Tri", "triangle"), ("T_Dia", "diamond")):
        p = tmp_path / f"{tid}.png"
        _make_icon(p, shape)
        icons[tid] = p

    tpl = TraitTemplates(icons)
    assert len(tpl) == 4

    frame = Image.new("RGB", (1920, 1080), (24, 28, 34))
    # Row 0: active T_Cross count=4
    _paste_trait_icon(frame, icons["T_Cross"], 70, 271, active=True)
    _paste_digit(frame, "4", 114, 277)
    # Row 1: active T_Ring count=10 (两位数)
    _paste_trait_icon(frame, icons["T_Ring"], 70, 324, active=True)
    _paste_digit(frame, "10", 111, 330)
    # Row 2: 被弹窗/噪声遮挡的空行 → 必须跳过不误判
    ImageDraw.Draw(frame).rectangle((60, 365, 210, 415), fill=(80, 72, 60))
    # Row 3: inactive T_Tri count=1 (暗底浅剪影，无亮数字也能兜底为 1)
    _paste_trait_icon(frame, icons["T_Tri"], 70, 430, active=False)

    found = detect_left_traits(frame, tpl, native=frame)
    by_id = {t.trait_id: t for t in found}
    assert set(by_id) == {"T_Cross", "T_Ring", "T_Tri"}
    assert by_id["T_Cross"].active and by_id["T_Cross"].count == 4
    assert by_id["T_Ring"].active and by_id["T_Ring"].count == 10
    assert (not by_id["T_Tri"].active) and by_id["T_Tri"].count == 1
    assert read_traits_zero_ocr(frame, tpl, native=frame) == (("T_Cross", 4), ("T_Ring", 10), ("T_Tri", 1))


def test_infer_match_direct_trait_id_and_away_board_ownership():
    st = UnitStats((600.0, 1080.0, 1944.0), (50.0, 75.0, 112.0), 30.0, 30.0, 0.7, 1, 0.0, 60.0)
    cat = Catalog(
        season="S19",
        patch="19.2",
        updated="2026-12-31",
        units={
            "U_A1": Unit("U_A1", "甲一", 2, ("T_Alpha", "T_Tank"), "坦克", "", "", st),
            "U_A2": Unit("U_A2", "甲二", 2, ("T_Alpha", "T_Carry"), "战士", "", "", st),
            "U_B1": Unit("U_B1", "乙一", 4, ("T_Beta", "T_B_UniqueTrait"), "战士", "", "", st),
            "U_B2": Unit("U_B2", "乙二", 4, ("T_Beta", "T_GuardB"), "坦克", "", "", st),
        },
        traits={
            "T_Alpha": Trait("T_Alpha", "甲系", "race", "", ()),
            "T_Tank": Trait("T_Tank", "甲坦", "job", "", ()),
            "T_Carry": Trait("T_Carry", "甲核", "job", "", ()),
            "T_Beta": Trait("T_Beta", "乙系", "race", "", ()),
            "T_B_UniqueTrait": Trait("T_B_UniqueTrait", "乙专属", "race", "", ()),
            "T_GuardB": Trait("T_GuardB", "乙卫", "job", "", ()),
        },
        items={},
        augments={},
    )
    assert resolve_traits(cat, [("T_Beta", 2), ("T_B_UniqueTrait", 1)]) == {"T_Beta": 2, "T_B_UniqueTrait": 1}

    # 客场场景：己方高置信视觉全是甲系，而左侧羁绊栏是乙系（属于敌方）→ 应把羁绊求解给敌方而不污染己方
    slots_a = [
        RawSlot(0, 2, 2, (), (("U_A1", 0.72),), True),
        RawSlot(3, 1, 2, (), (("U_A2", 0.70),), True),
    ]
    slots_b = [
        RawSlot(0, 3, 2, (), (("U_B1", 0.68),), True),
        RawSlot(0, 4, 2, (), (("U_B2", 0.44), ("U_A1", 0.41)), False),
    ]
    inf = infer_match(
        cat,
        None,
        stage="5-1",
        slots_a=slots_a,
        slots_b=slots_b,
        raw_traits=[("T_Beta", 2), ("T_B_UniqueTrait", 1), ("T_GuardB", 1)],
    )
    assert {u.unit_id for u in inf.team_a.units} == {"U_A1", "U_A2"}
    assert {u.unit_id for u in inf.team_b.units} == {"U_B1", "U_B2"}
    assert inf.meta_b[1].confident and inf.meta_b[1].source == "traits+visual"
