"""Emit the paired-difference table (with a symmetric half-width for the bar)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUM = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
OUT = ROOT / "results" / "figures" / "data"
OUT.mkdir(parents=True, exist_ok=True)

rt = SUM.get("robustness_tests") or {}
lines = []
for lv in ("0.1", "0.2", "0.3", "0.4", "0.5"):
    d = rt.get(lv)
    if not d:
        continue
    half = 0.5 * (d["hi"] - d["lo"])
    lines.append(f"{100*float(lv):.0f} {d['diff']:.4f} {half:.4f} "
                 f"{d['lo']:.4f} {d['hi']:.4f} {d['p_holm']:.4g}")

(OUT / "robust_diff.dat").write_text(
    "loss diff err lo hi p_holm\n" + "\n".join(lines) + "\n", encoding="utf-8")
print("wrote robust_diff.dat with", len(lines), "rows")
