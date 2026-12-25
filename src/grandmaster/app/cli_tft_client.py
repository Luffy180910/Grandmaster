"""检查云顶的独立客户端和读屏：``grandmaster tft client``、``grandmaster tft screen 截图.png``。

只打印够排查问题的内容，不打印令牌、账号编号和名字，方便直接发给别人看。
"""

from __future__ import annotations

from grandmaster.config import Settings
from grandmaster.data.tft import Catalog
from grandmaster.data.tft.details import NOTHING, Details, round_name


def cmd_client(_args, _settings: Settings) -> int:
    from grandmaster.data.tft.details import parse_details
    from grandmaster.data.tft.journal import own_rows, parse_history
    from grandmaster.game.lcu import LcuClient
    from grandmaster.game.tft_client import GAME_EXE, LAUNCHER_EXE, parse_command_line
    from grandmaster.system.process import command_line, process_ids

    pids = process_ids(LAUNCHER_EXE)
    print(f"{LAUNCHER_EXE}：{'在运行' if pids else '没有运行'}；{GAME_EXE}：{'在运行' if process_ids(GAME_EXE) else '没有运行'}")
    if not pids:
        return 1
    text = next((t for pid in pids if (t := command_line(pid))), None)
    creds = parse_command_line(text)
    print("启动参数：" + ("没有权限读，试试用管理员身份运行" if text is None else "读到了连接信息" if creds else "里面没有连接信息"))
    if creds is None:
        return 1
    try:
        found = LcuClient(creds, timeout=8.0).my_tft_matches()
    except Exception as exc:  # noqa: BLE001
        print(f"本机接口：连不上（{exc.__class__.__name__}）")
        return 1
    if found is None:
        print("本机接口：连上了，但没有返回战绩")
        return 1
    puuid, payload = found
    games, details = parse_history(payload, puuid), parse_details(payload, puuid)
    print(f"自己的战绩：读到 {len(games)} 局")
    for g in games[:5]:
        print(f"  第 {g.place} 名，队列 {g.queue}，S{g.set_no}，{len(g.pieces)} 个弈子；{_details_text(details.get(g.id, NOTHING))}")
    for _, info, me in list(own_rows(payload, puuid))[:1]:
        print("战绩里有哪些项（只列有什么，不写内容）：")
        print("  这一局：" + "、".join(sorted(info)))
        print("  自己的：" + "、".join(sorted(me)))
        for key in ("traits", "units"):
            rows = me.get(key)
            first = next((x for x in (rows if isinstance(rows, list) else ()) if isinstance(x, dict)), {})
            print(f"  {key} 里的：" + "、".join(sorted(first)))
    return 0


def _details_text(d: Details) -> str:
    """「数据」页那几列读到了什么，没读到的写「没有」：国服的写法和外服不一样时，一看就知道是哪几项。"""
    cells = (("版本", d.version), ("伤害", d.damage), ("淘汰", d.eliminated), ("剩余金币", d.gold),
             ("最后回合", d.last_round and f"{d.last_round}（{round_name(d.last_round)}）"), ("存活秒数", d.alive),
             ("激活的羁绊", None if d.traits is None else len(d.traits)))
    return "，".join(f"{name} {'没有' if value is None else value}" for name, value in cells)


def cmd_screen(args, settings: Settings, catalog: Catalog) -> int:
    """读一张游戏截图（整个游戏窗口，不带标题栏）。"""
    from PIL import Image

    from grandmaster.geometry import Rect
    from grandmaster.services.tft.recorder import make_scanner
    from grandmaster.vision.ocr import OcrUnavailable, create_backend
    from grandmaster.vision.tft.cards import cards_seen, strip_area
    from grandmaster.vision.tft.hud import HudReader

    image = Image.open(args.image).convert("RGB")
    window = Rect(0, 0, *image.size)

    def grab(r: Rect):
        return image.crop((r.left, r.top, r.right, r.bottom))

    hud = HudReader(grab).look(window)
    numbers = "没看到回合" if hud is None else "，".join([f"回合 {hud.stage}", *(
        f"{name} {'没读出来' if v is None else v}" for name, v in (("金币", hud.gold), ("等级", hud.level), ("血量", hud.hp)))])
    print(f"{image.width}×{image.height}，自己的数字：{numbers}")
    seen = cards_seen(grab(strip_area(window)), window)
    if sum(seen) < 2:
        print("没有选海克斯的界面")
        return 0 if hud else 1
    print("看到的卡：" + " ".join("有" if x else "无" for x in seen))
    try:
        backend = create_backend(settings.ocr_backend if settings.ocr_backend != "none" else "auto", settings.ocr_language)
    except OcrUnavailable as exc:
        raise SystemExit(f"文字识别不可用：{exc}") from exc
    scanner, ids = make_scanner(backend, catalog, grab)
    choice = scanner.look(window)
    if choice is None:
        print("海克斯的名字都没认出来")
        return 1
    print("海克斯：" + "、".join(catalog.augments[ids[n]].name if n is not None else "没认出来" for n in choice.names))
    print(f"回合：{choice.stage or '没读出来'}（{backend.name}）")
    return 0
