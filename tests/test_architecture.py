"""分层检查：上层可以用下层，反过来不行；纯计算的部分不能依赖 Qt。"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "grandmaster"
BASE = {"geometry", "config", "version"}
# 每一层可以引用哪些层（自己和 BASE 总是可以）
ALLOWED = {
    "data": set(),
    "game": set(),
    "system": set(),
    "engine": {"data"},
    "vision": {"system"},
    "services": {"data", "engine", "game", "vision", "system"},
    "ui": {"data", "engine", "services", "system"},  # 界面不直接截屏、不直接读客户端
    "app": {"data", "engine", "game", "vision", "system", "services", "ui"},
}
NO_QT = {"data", "engine", "game", "vision", "geometry", "config", "version"}


def imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def layer_of(path: Path) -> str:
    rel = path.relative_to(SRC)
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def test_every_module_belongs_to_a_layer():
    known = set(ALLOWED) | BASE | {"__init__", "__main__", "_build"}
    assert {layer_of(p) for p in SRC.rglob("*.py")} <= known


def test_dependencies_point_downwards():
    wrong = []
    for path in SRC.rglob("*.py"):
        layer = layer_of(path)
        if layer.startswith("__"):
            continue
        allowed = ALLOWED.get(layer, set()) | BASE | {layer, "_build"}
        for name in imports(path):
            parts = name.split(".")
            if parts[0] == "grandmaster" and len(parts) > 1 and parts[1] not in allowed:
                wrong.append(f"{path.relative_to(SRC)} 引用了 {name}")
    assert not wrong, "\n".join(sorted(wrong))


def test_the_two_modes_do_not_use_each_other():
    """每一层里，大乱斗的放 aram/，云顶的放 tft/，两边都用的放外面。一边要用另一边的东西时，把它挪到外面。"""
    other = {"aram": "tft", "tft": "aram"}
    wrong = [f"{path.relative_to(SRC)} 引用了 {name}" for path in SRC.rglob("*.py")
             for mode in other.keys() & set(path.relative_to(SRC).parts) for name in imports(path) if other[mode] in name.split(".")]
    assert not wrong, "\n".join(sorted(wrong))


def test_core_does_not_depend_on_qt():
    wrong = [str(p.relative_to(SRC)) for p in SRC.rglob("*.py")
             if layer_of(p) in NO_QT and any(n.split(".")[0] == "PySide6" for n in imports(p))]
    assert not wrong


def test_only_three_things_are_ever_sent_to_the_client():
    """读客户端和游戏的这一层，除了接受对局、选人时发一句话、自定义房间里换替补席上的英雄，全部只读（AGENTS.md 第 3 节第 1 条）。

    要加别的写操作，先问作者。
    """
    writes = sorted(ast.unparse(node.args[0]) for path in (SRC / "game").rglob("*.py")
                    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"post", "put", "patch", "delete", "request"})
    assert len(writes) == 3, writes
    assert "{CONVERSATIONS}/" in writes[0] and writes[0].strip("'\"").endswith("/messages"), writes
    assert "{CHAMP_SELECT}/bench/swap/" in writes[1], writes
    assert "{READY_CHECK}/accept" in writes[2], writes


def names_in(path: Path) -> set[str]:
    """代码里用到的名字，不算注释和说明文字。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def test_bench_swaps_come_only_from_a_click():
    """替补席：能发换人的只有 services/aram/bench.py，会叫它发的只有页面上的按钮。别的功能不能拿来自动换。"""
    senders = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "swap_in_custom_room" in names_in(p)}
    assert senders == {"services/aram/bench.py"}
    clickers = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "swap" in names_in(p)}
    assert clickers == {"ui/pages/aram/bench.py"}


def test_keys_are_only_typed_in_one_place():
    """会模拟按键的只有 system/typist.py；鼠标、键盘钩子、读写别的程序的内存哪里都不许有。"""
    typing = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "SendInput" in names_in(p)}
    assert typing == {"system/typist.py"}
    banned = {"keybd_event", "mouse_event", "SetCursorPos", "SetWindowsHookExW", "SetWindowsHookExA", "ReadProcessMemory",
              "WriteProcessMemory", "CreateRemoteThread", "VirtualAllocEx"}
    assert not {f"{p.relative_to(SRC)} {name}" for p in SRC.rglob("*.py") for name in names_in(p) & banned}


def test_only_quick_chat_can_type():
    """打字只能从快捷发话那里用：别的功能不能顺手拿来自动发东西。"""
    users = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "grandmaster.system.typist" in imports(p)}
    assert users == {"services/quick_chat.py"}
    speakers = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "say_in_champ_select" in names_in(p)}
    assert speakers == {"services/quick_chat.py"}


WRITING = {"write_text", "write_bytes", "open", "dump", "dumps", "logging", "print"}


def test_looking_up_players_stays_in_memory():
    """查到的队友和对手战绩不写文件，也不和发话连起来（AGENTS.md 第 3 节第 2 条）。"""
    for name in ("services/aram/players.py", "data/aram/players.py", "engine/aram/players.py", "game/lcu/seats.py"):
        assert not names_in(SRC / name) & WRITING, name
    assert not {n for n in imports(SRC / "services/quick_chat.py") if "players" in n}


def test_judging_players_stays_in_memory():
    """赛后小结给别人打分，只给自己看：不写文件，也不和发话、上局查的战绩连起来（AGENTS.md 第 3 节第 2 条）。"""
    files = ("services/aram/post_game.py", "data/aram/post_game.py", "engine/aram/post_game.py", "ui/pages/aram/post_game.py",
             "ui/widgets/aram/post_game.py", "ui/ingame/post_game.py")
    for name in files:
        assert not names_in(SRC / name) & (WRITING | {"clipboard", "setClipboard"}), name
        assert not {n for n in imports(SRC / name) if n.endswith((".players", ".quick_chat", ".typist"))}, name
    for name in ("services/quick_chat.py", "services/aram/players.py", "engine/aram/players.py", "data/aram/players.py"):
        assert not {n for n in imports(SRC / name) if "post_game" in n}, name


def test_files_stay_small():
    """单个文件超过 450 行说明管的事太多了，该拆开。"""
    big = {str(p.relative_to(SRC)): n for p in SRC.rglob("*.py")
           if (n := len(p.read_text(encoding="utf-8").splitlines())) > 450}
    assert not big
