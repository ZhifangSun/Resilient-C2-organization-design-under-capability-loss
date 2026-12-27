# -*- coding: utf-8 -*-
"""Run the two re-implemented recent-method baselines on the base scenario.

Seeds are paired with the main and existing external experiments.  Each method
writes ``results/raw/external_<method>.csv``.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim.runner import Task, run_batch, write_csv        # noqa: E402
from scripts.run_all import DEFAULT_CFG                     # noqa: E402

METHODS = ("PGQ", "ALCARO")
SEEDS = list(range(30))


def main() -> int:
    out_dir = ROOT / "results" / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    for m in METHODS:
        tasks = [Task(experiment="external", method=m, scenario="base", seed=s,
                      config=DEFAULT_CFG) for s in SEEDS]
        rows = run_batch(tasks, workers=8)
        out = out_dir / f"external_{m}.csv"
        write_csv(out, rows)
        print("wrote", out, len(rows), "rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
