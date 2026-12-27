"""分层检查：上层可以用下层，反过来不行；两个模式各放各的；纯计算的部分不能依赖 Qt；不碰游戏进程内存。"""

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
MODES = {"aram", "tft"}
# 把两个模式拼到一起的地方，只有它们（和 app/）可以两边都引用
ASSEMBLY = {"services/controller.py", "ui/window.py", "ui/ingame/layer.py"}


def module_of(path: Path) -> str:
    return ".".join(("grandmaster", *path.relative_to(SRC).with_suffix("").parts)).removesuffix(".__init__")


MODULES = {module_of(p) for p in SRC.rglob("*.py")}


def imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module, *(MODULES & {f"{node.module}.{a.name}" for a in node.names})}  # from 包 import 模块 也算
    return found


def layer_of(path: Path) -> str:
    rel = path.relative_to(SRC)
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def modes_in(parts) -> set[str]:
    """文件路径或模块名里写着哪个模式，公共的是空的。"""
    return MODES & set(parts)


def assembles(path: Path) -> bool:
    return layer_of(path) == "app" or path.relative_to(SRC).as_posix() in ASSEMBLY


def names_in(path: Path) -> set[str]:
    """代码里用到的名字，不算注释和说明文字。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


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
    wrong = [f"{path.relative_to(SRC)} 引用了 {name}" for path in SRC.rglob("*.py")
             for mode in modes_in(path.relative_to(SRC).parts) for name in imports(path) if modes_in(name.split(".")) - {mode}]
    assert not wrong, "\n".join(sorted(wrong))


def test_shared_code_does_not_know_the_modes():
    """两边都用的不能反过来引用某个模式的：要知道是哪个模式才能做的事，放进那个模式里做。"""
    wrong = [f"{path.relative_to(SRC)} 引用了 {name}" for path in SRC.rglob("*.py")
             if not modes_in(path.relative_to(SRC).parts) and not assembles(path)
             for name in imports(path) if modes_in(name.split("."))]
    assert not wrong, "\n".join(sorted(wrong))


def test_what_only_one_mode_uses_lives_with_it():
    """放在外面、却只有一个模式在用的，要挪进那个模式。拼装的地方用不用不算。"""
    users: dict[str, list[Path]] = {}
    for path in SRC.rglob("*.py"):
        if not assembles(path):
            for name in imports(path):
                users.setdefault(name, []).append(path)
    wrong = []
    for path in SRC.rglob("*.py"):
        name = module_of(path)
        if modes_in(name.split(".")) or assembles(path) or path.name == "__init__.py":
            continue
        who = [modes_in(p.relative_to(SRC).parts) for p in users.get(name, ()) if p != path]
        if who and all(who) and len(set.union(*who)) == 1:
            wrong.append(f"{path.relative_to(SRC)} 只有 {set.union(*who).pop()} 在用")
    assert not wrong, "\n".join(sorted(wrong))


def test_core_does_not_depend_on_qt():
    wrong = [str(p.relative_to(SRC)) for p in SRC.rglob("*.py")
             if layer_of(p) in NO_QT and any(n.split(".")[0] == "PySide6" for n in imports(p))]
    assert not wrong


def test_no_process_memory_access():
    """反作弊保护底线：不读写别的进程的内存、不远程注入。"""
    banned = {"ReadProcessMemory", "WriteProcessMemory", "CreateRemoteThread", "VirtualAllocEx"}
    assert not {f"{p.relative_to(SRC)} {name}" for p in SRC.rglob("*.py") for name in names_in(p) & banned}


def test_files_stay_small():
    """单个文件超过 450 行说明管的事太多了，该拆开。"""
    big = {str(p.relative_to(SRC)): n for p in SRC.rglob("*.py")
           if (n := len(p.read_text(encoding="utf-8").splitlines())) > 450}
    assert not big
