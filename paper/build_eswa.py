# -*- coding: utf-8 -*-
"""Build the ESWA CAS manuscript: pdflatex -> bibtex -> pdflatex x2."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
stem = "cas-dc-sample"

def run(cmd):
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout

out = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", stem + ".tex"])
if "Fatal error" in out or "! " in out:
    print(out[-3000:])
    sys.exit(1)
out = run(["bibtex", stem])
print(out[-1200:])
for _ in range(2):
    out = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", stem + ".tex"])
    if "Fatal error" in out:
        print(out[-3000:])
        sys.exit(1)

log = open(stem + ".log", encoding="utf-8", errors="replace").read()
print("undefined refs", log.count("undefined"))
print("errors", log.count("\n! "))
print("pages:", [l for l in out.splitlines() if "Output written" in l][-1:])
