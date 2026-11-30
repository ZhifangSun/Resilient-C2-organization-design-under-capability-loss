"""Record the budget and the calibration target in every result row.

The budget sweep and the difficulty sweep need these two columns to be grouped
correctly downstream.  Worker processes import the module from disk, so this
takes effect for the experiments that start after the patch.
"""

import io

BASE = r"F:\实验研究\基于能力魔方的C2组织快速适变设计\c2adapt"
P = BASE + r"\c2sim\runner.py"
s = io.open(P, encoding="utf-8").read()

s = s.replace('        "theta": round(rec.theta, 4),',
              '        "theta": round(rec.theta, 4),\n        "pop": int(cfg.pop),\n        "gens": int(cfg.gens),\n        "target": float(task.target),')
io.open(P, "w", encoding="utf-8").write(s)
print("runner records pop/gens/target")
