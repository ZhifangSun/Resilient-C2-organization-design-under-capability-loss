"""Pgfplots source for the reliability figure, read from the reliability CSV."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "TIV_latex" / "figures" / "fig_reliability.tex"

AXIS = r"""  width=.48\columnwidth,height=4.9cm,
  xmin=.005,xmax=.205,
  xtick={0.01,0.05,0.10,0.15,0.20},
  xticklabels={.01,.05,.10,.15,.20},
  scaled x ticks=false,
  tick label style={font=\scriptsize},label style={font=\scriptsize},
  axis lines*=left,line width=.5pt,
  grid=major,grid style={black!10,line width=.3pt}"""

TEX = r"""% Generated from results/reliability.csv; do not edit by hand.
\begin{figure}[!t]
\centering
\subfloat[Organizational availability\label{fig:rel-avail}]{%
\begin{tikzpicture}
\begin{axis}[
__AXIS__,
  ymin=.90,ymax=1.005,
  ytick={0.90,0.95,1.00},
  xlabel={failure rate $p$},ylabel={$A_O$}]
\addplot[draw=cubeBlue,mark=*,mark size=1.6pt,line width=.9pt]
  table[x=p,y=availability] {../c2adapt/results/figures/data/reliability_SDMRE.dat};
\end{axis}
\end{tikzpicture}}\hfill
\subfloat[Expected completion\label{fig:rel-er}]{%
\begin{tikzpicture}
\begin{axis}[
__AXIS__,
  ymin=.66,ymax=.93,
  ytick={0.70,0.75,0.80,0.85,0.90},
  xlabel={failure rate $p$},ylabel={$E[R]$},
  legend style={draw=none,font=\scriptsize,at={(0.02,0.02)},anchor=south west,
                row sep=1pt,inner sep=2pt}]
\addplot[draw=seriesSD,mark=square*,mark size=1.6pt,line width=.9pt]
  table[x=p,y=er_retain] {../c2adapt/results/figures/data/reliability_SD.dat};
\addlegendentry{retain, static}
\addplot[draw=seriesSDMRE,mark=*,mark size=1.6pt,line width=.9pt]
  table[x=p,y=er_retain] {../c2adapt/results/figures/data/reliability_SDMRE.dat};
\addlegendentry{retain, proposed}
\addplot[draw=cubeGold,mark=triangle*,mark size=1.9pt,line width=.9pt,dashed]
  table[x=p,y=er_rebuild] {../c2adapt/results/figures/data/reliability_SDMRE.dat};
\addlegendentry{rebuild}
\end{axis}
\end{tikzpicture}}
\caption{Reliability of the deployed organization under independent platform
failure. (a) Probability that a certified organization exists for the surviving
inventory, computed over every failure scenario of the 14 platform-hosting cells.
(b) Expected mission completion when the damaged structure is kept (solid) or
rebuilt from the survivors (dashed). Both responses start from the organization
deployed at the first event.}
\label{fig:reliability}
\end{figure}
"""

OUT.write_text(TEX.replace("__AXIS__", AXIS), encoding="utf-8")
print("wrote", OUT)
