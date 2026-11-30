"""Generate the scenario tables from the calibrated inventory and missions."""

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim.model import PLATFORM_BY_ID, build_inventory
from c2sim.objectives import normalise_supply
from c2sim.organization import HStruct
from c2sim.scenario import base_scenario, calibrate_scenario
from c2sim.sim import calibrate_to_target

cells = build_inventory()
normalise_supply(cells)
plats = {k: copy.copy(v) for k, v in PLATFORM_BY_ID.items()}
scen = calibrate_to_target(calibrate_scenario(base_scenario(), cells), cells, plats,
                           HStruct(), target=1.00)

out = ROOT / "results" / "tables"
out.mkdir(parents=True, exist_ok=True)

lines = [r"\begin{tabularx}{\columnwidth}{lL{.24\columnwidth}cccl}", r"\toprule",
         r"ID & Mission & Domain & $D_D$ & $D_C$ & $D_E$ \\", r"\midrule"]
for m in scen.missions:
    lines.append(rf"{m.mid} & {m.name} & {m.domain} & {m.demand[0]:.3f} & "
                 rf"{m.demand[1]:.3f} & {m.demand[2]:.3f} \\")
lines += [r"\midrule",
          r"\multicolumn{6}{l}{\emph{E1} ($t=20$): M2 priority rises, requirement $\times1.35$}\\",
          r"\multicolumn{6}{l}{\emph{E2} ($t=45$): CG-1, the air-defence command cruiser, is lost}\\",
          r"\multicolumn{6}{l}{\emph{E3} ($t=70$): M6 time-sensitive strike is added}\\",
          r"\bottomrule", r"\end{tabularx}"]
(out / "tab_scenario_missions.tex").write_text("\n".join(lines), encoding="utf-8")

loads = {}
hosted = {}
for c in cells:
    loads[c.platform] = loads.get(c.platform, 0.0) + c.load
    hosted[c.platform] = hosted.get(c.platform, 0) + 1
lines = [r"\begin{tabularx}{\columnwidth}{L{.32\columnwidth}ccY}", r"\toprule",
         r"Platform & Capacity & Cells & Load \\", r"\midrule"]
for pid, p in sorted(PLATFORM_BY_ID.items()):
    lines.append(rf"{pid} & {p.cap:.0f} & {hosted.get(pid, 0)} & {loads.get(pid, 0.0):.1f} \\")
lines += [r"\midrule",
          rf"Total & {sum(p.cap for p in PLATFORM_BY_ID.values()):.0f} & {len(cells)} & "
          rf"{sum(loads.values()):.1f} \\",
          r"\bottomrule", r"\end{tabularx}"]
(out / "tab_scenario_platforms.tex").write_text("\n".join(lines), encoding="utf-8")
print("scenario tables written")
