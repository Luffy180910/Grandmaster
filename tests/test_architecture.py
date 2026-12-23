"""分层检查：上层可以用下层，反过来不行；纯计算的部分不能依赖 Qt。"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "hexaram"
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
            if parts[0] == "hexaram" and len(parts) > 1 and parts[1] not in allowed:
                wrong.append(f"{path.relative_to(SRC)} 引用了 {name}")
    assert not wrong, "\n".join(sorted(wrong))


def test_core_does_not_depend_on_qt():
    wrong = [str(p.relative_to(SRC)) for p in SRC.rglob("*.py")
             if layer_of(p) in NO_QT and any(n.split(".")[0] == "PySide6" for n in imports(p))]
    assert not wrong


def test_accepting_a_match_is_the_only_action_we_send():
    """读客户端和游戏的这一层，除了接受对局全部只读（AGENTS.md 第 3 节第 1 条）。要加别的写操作，先问作者。"""
    writes = [f"{path.relative_to(SRC).as_posix()} {ast.unparse(node)}" for path in (SRC / "game").rglob("*.py")
              for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in {"post", "put", "patch", "delete", "request"}]
    assert len(writes) == 1 and "{READY_CHECK}/accept" in writes[0], writes


def test_files_stay_small():
    """单个文件超过 450 行说明管的事太多了，该拆开。"""
    big = {str(p.relative_to(SRC)): n for p in SRC.rglob("*.py")
           if (n := len(p.read_text(encoding="utf-8").splitlines())) > 450}
    assert not big
