"""Run a slice of the main experiment for the 300-seed replication.

Each invocation appends its rows to results/raw/main300.csv, so a long sweep can
be split into pieces that survive a terminated process.

    python scripts/run_main_slice.py SDMRE 0 25 --workers 6
"""

from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim.runner import Task, run_batch      # noqa: E402
from scripts.run_all import DEFAULT_CFG       # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "raw" / "main300.csv"


def main() -> int:
    method = sys.argv[1]
    start, stop = int(sys.argv[2]), int(sys.argv[3])
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 6

    tasks = [Task(experiment="main300", method=method, scenario="base", seed=s,
                  config=DEFAULT_CFG) for s in range(start, stop)]
    t0 = time.perf_counter()
    rows = run_batch(tasks, workers=workers)
    dt = time.perf_counter() - t0

    exists = OUT.exists()
    with OUT.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
    print(f"{method} seeds {start}-{stop - 1}: {len(rows)} rows in {dt:.0f}s "
          f"({dt / max(1, len(rows)):.1f}s per run)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
