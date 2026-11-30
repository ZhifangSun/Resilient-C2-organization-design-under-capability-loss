"""Dump the organization and its structural report for the case study.

Writes results/case_study.csv (one row per stage) and
results/case_organization.csv (the entity list of the last stage), and prints the
same content, so every indicator in the case-study tables has a file source.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import c2sim.baselines as B                       # noqa: E402
from c2sim.runner import Task, run_task           # noqa: E402
from scripts.run_all import DEFAULT_CFG           # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
records = []
_orig_init = B.SDMRE.initial
_orig_resp = B.SDMRE.respond


def patched_init(self, state):
    plan = _orig_init(self, state)
    records.append((None, plan))
    return plan


def patched_resp(self, state, ev):
    plan = _orig_resp(self, state, ev)
    records.append((ev, plan))
    return plan


B.SDMRE.initial = patched_init
B.SDMRE.respond = patched_resp

task = Task(experiment="main", method="SDMRE", scenario="base", seed=0,
            config=DEFAULT_CFG)
rec = run_task(task)

print("stage completion:", [round(float(rec[f"comp{k}"]), 4) for k in range(4)])
print("selected cells  :", [int(rec[f"n{k}"]) for k in range(4)])
print()
print(f"{'stage':>6} {'t':>6} {'kind':>14} {'ent':>4} {'dep':>4} {'span':>5} "
      f"{'cells':>6} {'edges':>6} {'redun':>6} {'lat_ms':>7} {'xplat':>6} {'valid':>6}")

rows = []
for i, (ev, plan) in enumerate(records):
    if plan.org is None:
        continue
    r = plan.org.report
    t = 0.0 if ev is None else float(ev.t)
    kind = "initial" if ev is None else str(ev.kind)
    rows.append({
        "stage": i,
        "t": t,
        "event": kind,
        "entities": r.n_entities,
        "depth": r.depth,
        "span": r.max_span,
        "cells": r.n_cells,
        "command_edges": r.n_command_edges,
        "redundancy": round(r.redundancy, 4),
        "mean_info_latency_ms": round(r.mean_info_latency, 2),
        "cross_platform_share": round(r.cross_platform_share, 4),
        "valid": r.valid,
    })
    print(f"{i:>6} {t:>6.1f} {kind:>14} {r.n_entities:>4} {r.depth:>4} "
          f"{r.max_span:>5} {r.n_cells:>6} {r.n_command_edges:>6} "
          f"{r.redundancy:>6.2f} {r.mean_info_latency:>7.1f} "
          f"{r.cross_platform_share:>6.2f} {str(r.valid):>6}")

out = ROOT / "results" / "case_study.csv"
with out.open("w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
print("\nwrote", out)

ent = ROOT / "results" / "case_organization.csv"
with ent.open("w", newline="", encoding="utf-8") as fh:
    writer = csv.writer(fh)
    writer.writerow(["stage", "entity", "level", "domain", "platform",
                     "cells", "kind", "parent"])
    for i, (ev, plan) in enumerate(records):
        if plan.org is None:
            continue
        for e in sorted(plan.org.entities, key=lambda x: (x.level, x.eid)):
            writer.writerow([i, f"e{e.eid}", e.level, e.domain, e.platform,
                             len(e.cells), e.kind, e.parent])
print("wrote", ent)
