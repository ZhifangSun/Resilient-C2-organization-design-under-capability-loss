"""Compare the 30-page backup with the 14-page submission, section by section."""

import io
import re
from pathlib import Path

BASE = Path(r"F:\实验研究\基于能力魔方的C2组织快速适变设计\TIV_latex")
OLD = BASE / "backup_30page_20261116-1135" / "bare_jrnl_new_sample4.tex"
NEW = BASE / "bare_jrnl_14p.tex"

DROP = re.compile(
    r"\\begin\{(table\*?|figure\*?|tabularx?\*?|algorithm\*?|thebibliography)\}.*?"
    r"\\end\{\1\}", re.S)


def prose(t):
    t = DROP.sub(" ", t)
    t = re.sub(r"\$[^$]*\$", " ", t)
    t = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", t)
    return len(t.split())


def stats(path):
    s = io.open(path, encoding="utf-8").read()
    body = s[s.find(r"\begin{document}"):]
    secs = re.split(r"(?=\\section\{)", body)
    rows = []
    for part in secs:
        m = re.match(r"\\section\{([^}]*)\}", part)
        rows.append((m.group(1) if m else "(front)", prose(part)))
    counts = {
        "figures": len(re.findall(r"\\begin\{figure", body)),
        "tables": len(re.findall(r"\\begin\{table", body)),
        "algorithms": len(re.findall(r"\\begin\{algorithm", body)),
        "equations": len(re.findall(r"\\begin\{equation\}", body)),
        "definitions": len(re.findall(r"Definition~?\d|Definition~?\d+ \(", body)),
        "lemmas": len(re.findall(r"Lemma~?\d", body)),
        "propositions": len(re.findall(r"Proposition~?\d", body)),
        "citations": len(re.findall(r"\\cite\{", body)),
    }
    return rows, counts, sum(r[1] for r in rows)


for label, path in (("30-page backup", OLD), ("14-page submission", NEW)):
    rows, counts, total = stats(path)
    print(f"=== {label} ===")
    for name, w in rows:
        print(f"  {w:6d}  {name}")
    print(f"  {total:6d}  TOTAL prose words")
    print("  ", counts)
    print()
