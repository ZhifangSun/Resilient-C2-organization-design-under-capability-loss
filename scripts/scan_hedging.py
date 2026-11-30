"""Scan the shortened manuscript for hedging and defensive phrasing."""

import io
import re
import sys

P = r"F:\实验研究\基于能力魔方的C2组织快速适变设计\TIV_latex\bare_jrnl_14p.tex"
s = io.open(P, encoding="utf-8").read()

body = s[s.find(r"\begin{abstract}"): s.find(r"\bibliographystyle")]
# drop float bodies so captions do not dominate the hit list
body = re.sub(r"\\begin\{(table\*?|figure\*?|algorithm\*?)\}.*?\\end\{\1\}", " ", body, flags=re.S)
sentences = re.split(r"(?<=[.;:])\s+", " ".join(body.split()))

PATTERNS = [
    r"\bmay\b", r"\bmight\b", r"\bcould\b", r"\bperhaps\b", r"\barguably\b",
    r"\bappears? to\b", r"\bseems? to\b", r"\btends? to\b", r"\bsuggests? that\b",
    r"\bwe believe\b", r"\bin our view\b", r"\bit is possible\b", r"\blikely\b",
    r"\bsomewhat\b", r"\bto some extent\b", r"\bnot a claim\b", r"\bdo not claim\b",
    r"\bcannot be ruled out\b", r"\bshould be interpreted\b", r"\bwe caution\b",
    r"\bremains? unclear\b", r"\bpossibly\b", r"\bpresumably\b",
]

hits = []
for sent in sentences:
    for pat in PATTERNS:
        if re.search(pat, sent, flags=re.I):
            hits.append((pat, sent.strip()))
            break

print(f"{len(hits)} candidate sentence(s)\n")
for pat, sent in hits:
    print(f"[{pat}] {sent[:240]}")
    print()
