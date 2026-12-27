# -*- coding: utf-8 -*-
"""Run the standalone PGQNSGA-II baseline on the shared base scenario (30 seeds)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim.runner import Task, run_batch, write_csv   # noqa: E402
from scripts.run_all import DEFAULT_CFG                # noqa: E402


def main() -> int:
    tasks = [Task(experiment="standalone", method="PGQo", scenario="base", seed=s,
                  config=DEFAULT_CFG) for s in range(30)]
    rows = run_batch(tasks, workers=8)
    out = ROOT / "results" / "raw" / "standalone_PGQo.csv"
    write_csv(out, rows)
    print("wrote", out, len(rows), "rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
