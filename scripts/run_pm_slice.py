"""Run a slice of the measurement-driven baseline and append it to the CSV.

The full 30-seed sweep is split into slices so that each invocation finishes in
a couple of minutes and the results are never lost to a terminated process.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim.runner import Task, run_task     # noqa: E402
from scripts.run_all import DEFAULT_CFG     # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "raw" / "external_PM.csv"


def main() -> int:
    start, stop = int(sys.argv[1]), int(sys.argv[2])
    rows = []
    for seed in range(start, stop):
        r = run_task(Task(experiment="external", method="PM", scenario="base",
                          seed=seed, config=DEFAULT_CFG))
        rows.append(r)
        print(f"  seed {seed}: completion={float(r['completion_mean']):.3f} "
              f"wall={float(r['wall_s']):.1f}s", flush=True)

    fields = list(rows[0])
    exists = OUT.exists()
    with OUT.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
    print(f"appended {len(rows)} rows to {OUT}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
