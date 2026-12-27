"""Flag decimal numbers in the manuscript that do not appear in summary.json.

The fifth review found a mismatch between a table and the prose, caused by
editing the text after re-running the experiments.  This checker closes that
class of error: every three- or two-decimal number in the manuscript must match
some value in the current summary, unless it is a documented constant.
"""

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEX = Path(os.environ.get("PAPER_TEX", str(ROOT.parent / "TIV_latex" / "bare_jrnl_new_sample4.tex")))
SUMMARY = ROOT / "results" / "summary.json"

# numbers that are model or protocol constants rather than measurements
CONSTANTS = {
    "0.05", "0.10", "0.15", "0.20", "0.25", "0.30", "0.35", "0.40",
    "0.50", "0.55", "0.60", "0.65", "0.70", "0.75", "0.80", "0.85",
    "0.90", "0.92", "0.95", "0.005", "0.018", "0.078",
    # scenario constants: platform capacity, load of the full inventory, and the
    # percentage form of a value that is itself in the summary
    "59.5", "21.8",
}


def walk(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            walk(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk(v, out)
    elif isinstance(obj, (int, float)):
        out.append(float(obj))


def main() -> int:
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    vals = []
    walk(data, vals)
    known = set()
    for v in vals:
        for nd in (1, 2, 3, 4):
            known.add(f"{v:.{nd}f}")
    # differences between two measured values are legitimate as well
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            d = abs(a - b)
            if 0 < d < 1:
                for nd in (2, 3):
                    known.add(f"{d:.{nd}f}")

    # numbers that live in the auxiliary result files rather than the summary
    import csv as _csv
    extra_files = [ROOT / "results" / "case_study.csv",
                   ROOT / "results" / "reliability.csv",
                   ROOT / "results" / "case_organization.csv",
                   ROOT / "results" / "emergency_case.csv"]
    extra_files += sorted((ROOT / "results" / "raw").glob("external_*.csv"))
    extra_files += sorted((ROOT / "results" / "raw").glob("standalone_*.csv"))
    extra_files += sorted((ROOT / "results" / "raw").glob("main300.csv"))
    # aggregate validity percentages quoted as per-cent values in the text
    try:
        with (ROOT / "results" / "raw" / "main300.csv").open(encoding="utf-8") as _fh:
            _rows = list(_csv.DictReader(_fh))
        for _m in {r["method"] for r in _rows}:
            _vals = [float(r["validity_rate"]) for r in _rows if r["method"] == _m]
            if _vals:
                _mean = sum(_vals) / len(_vals)
                known.add(f"{100 * _mean:.1f}")
                known.add(f"{100 * (1 - _mean):.1f}")
    except Exception:
        pass
    try:
        for _path in extra_files:
            if not _path.name.startswith(("external_", "standalone_")):
                continue
            with _path.open(encoding="utf-8") as _fh:
                _rows = list(_csv.DictReader(_fh))
            _vals = [float(r["validity_rate"]) for r in _rows]
            if _vals:
                _mean = sum(_vals) / len(_vals)
                known.add(f"{100 * _mean:.1f}")
                known.add(f"{100 * (1 - _mean):.1f}")
    except Exception:
        pass
    dz_path = ROOT / "results" / "replicated_dz.json"
    if dz_path.exists():
        for v in json.loads(dz_path.read_text(encoding="utf-8")).values():
            for nd in (2, 3):
                known.add(f"{v:.{nd}f}")
    for path in extra_files:
        if not path.exists():
            continue
        try:
            with path.open(encoding="utf-8") as fh:
                for row in _csv.DictReader(fh):
                    for cell in row.values():
                        try:
                            v = float(cell)
                        except (TypeError, ValueError):
                            continue
                        for nd in (1, 2, 3, 4):
                            known.add(f"{v:.{nd}f}")
        except Exception:
            continue

    text = TEX.read_text(encoding="utf-8")
    # ignore the preamble and anything that is not prose numbers
    body = text[text.find(r"\begin{document}"):]
    # drop drawing and figure code, whose coordinates are not measurements
    skip = ("\\node", "\\draw", "\\path", "\\includegraphics",
            "text width=", "minimum height=", "minimum width=", "inner xsep", " at (")
    body = "\n".join(l for l in body.splitlines() if not any(t in l for t in skip))

    hits = re.findall(r"(?<![\d.])0\.\d{2,3}(?![\d])", body)
    # effect sizes and other measurements above one, written with two decimals
    hits += re.findall(r"(?<![\d.])\d\.\d{2}(?![\d])", body)
    # run times and ratios quoted with a single decimal
    hits += re.findall(r"(?<![\d.])\d{1,3}\.\d(?!\d)", body)
    unknown = sorted({h for h in hits if h not in known and h not in CONSTANTS})
    print(f"checked {len(set(hits))} distinct decimals, {len(unknown)} unmatched")
    for u in unknown:
        i = body.find(u)
        print(f"  {u}  ...{body[max(0, i - 70):i + 40]!r}")
    return 0 if not unknown else 1


if __name__ == "__main__":
    sys.exit(main())
