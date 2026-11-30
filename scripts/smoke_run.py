"""Smoke test for the released artifact: one run of the proposed method."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim.runner import Task, run_task
from scripts.run_all import DEFAULT_CFG

r = run_task(Task(experiment="smoke", method="SDMRE", scenario="base", seed=0,
                  config=DEFAULT_CFG))
print(f"completion={float(r['completion_mean']):.3f} "
      f"validity={float(r['validity_rate']):.2f} "
      f"wall={float(r['wall_s']):.1f}s")
