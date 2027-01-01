"""ARAMKit 统计口径与启发式参数离线校准脚本（5 项量化实验）。

用法：
    .venv/bin/python tools/calibrate_aramkit.py [aramkit_dir] [--out report.md]

覆盖 5 项可复现实验（子模块位于 ``tools/aramkit_calib/``）：
1. ``tiers.py``：分轮次 Δ 分位数与 TIER_THRESHOLDS 校准 + 独立 (all - high) → high 经验贝叶斯分层收缩；
2. ``bias.py``：augmentCombinations 小样本偏差量化 + 蓝红方交互残差排查；
3. ``slots.py``：流派内后置装与跨流派槽位对比、过滤差集与技能加点分支验证。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from aramkit_calib import read_raw_all
from aramkit_calib.bias import exp2_combinations_and_sides
from aramkit_calib.slots import exp3_route_vs_slots, exp4_filtered_vs_unfiltered, exp5_skills_and_ability_changes
from aramkit_calib.tiers import exp1_tiers_and_hierarchy
from grandmaster.engine.aram.augments import SYNERGY_MIN_GAMES, TIER_THRESHOLDS
from grandmaster.engine.aram.items import ITEM_PRIOR


def run_all(aramkit_dir: Path) -> str:
    details, champs, items, augs = read_raw_all(aramkit_dir)
    state_p = aramkit_dir / "client-data-state.json"
    state = json.loads(state_p.read_text(encoding="utf-8-sig")) if state_p.is_file() else {}
    patch = state.get("gameVersion", "unknown")
    header = [
        f"# ARAMKit {patch} 统计口径与启发式参数量化校准报告",
        "",
        f"- 数据目录：`{aramkit_dir}`（英雄数：{len(details)}，总场次：`all={state.get('allMatches', 0):,}`，`high={state.get('highMatches', 0):,}`）",
        f"- 现行 `TIER_THRESHOLDS`：`{TIER_THRESHOLDS}`，`SYNERGY_MIN_GAMES={SYNERGY_MIN_GAMES}`，`ITEM_PRIOR={ITEM_PRIOR}`",
        "",
    ]
    sections = [
        *header,
        *exp1_tiers_and_hierarchy(aramkit_dir),
        "",
        *exp2_combinations_and_sides(aramkit_dir, details, champs, augs),
        "",
        *exp3_route_vs_slots(aramkit_dir, champs, items),
        "",
        *exp4_filtered_vs_unfiltered(details, items),
        "",
        *exp5_skills_and_ability_changes(details, champs),
        "",
    ]
    return "\n".join(sections)


def main() -> None:
    parser = argparse.ArgumentParser(description="ARAMKit 5 项统计口径与启发式参数离线校准")
    parser.add_argument("aramkit_dir", nargs="?", default="dist/Grandmaster/data/aramkit", help="ARAMKit 数据目录")
    parser.add_argument("--out", default="", help="可选：将完整 Markdown 报告写入该文件")
    args = parser.parse_args()
    report = run_all(Path(args.aramkit_dir))
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"已写入校准报告：{out_path}（{len(report.splitlines())} 行）")
    else:
        print(report)


if __name__ == "__main__":
    main()
