"""Generate the pgfplots figure fragments from the emitted data tables.

Every curve now reads a `.dat` table written by ``make_figure_data.py`` from
``results/raw/*.csv``, so the figures are visibly a function of the run records
rather than literal coordinates.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "figures"
DAT = "../c2adapt/results/figures/data"

COLOR = {"SD": "seriesSD", "RBA": "seriesRBA", "RD": "seriesRD",
         "SDMRE": "seriesSDMRE", "NSGA-II": "cubeGold", "greedy": "cubeTeal"}
FILL = {"SD": "seriesSD!15", "RBA": "seriesRBA!15", "RD": "seriesRD!15",
        "SDMRE": "seriesSDMRE!80"}


def table(name, x, y, err=None, extra=""):
    cols = f"x={x},y={y}" + (f",y error={err}" if err else "")
    return f"table[{cols}{extra}]{{{DAT}/{name}.dat}}"


def fig_events(main):
    if not main:
        return
    order = [m for m in ("SD", "RBA", "RD", "SDMRE") if m in main["methods"]]
    comp_plots, resp_plots = [], []
    for m in order:
        comp_plots.append(
            "\\addplot+[draw=%s,fill=%s,error bars/.cd,y dir=both,y explicit] %s;\n"
            "\\addlegendentry{%s}"
            % (COLOR[m], FILL[m], table(f"events_{m}", "stage", "mean", "sd"), m))
        if m != "SD":   # static design never reconfigures
            resp_plots.append(
                "\\addplot+[draw=%s,fill=%s,error bars/.cd,y dir=both,y explicit] %s;"
                % (COLOR[m], FILL[m], table(f"resp_{m}", "stage", "mean", "sd")))
    body = r"""\begin{figure*}[!t]
\centering
\subfloat[Mission completion (higher is better)\label{fig:event-completion}]{%
\begin{tikzpicture}
\begin{axis}[
  width=.47\textwidth,height=5.8cm,
  ybar,area legend,bar width=7.5pt,ymin=0,ymax=1.05,xmin=.45,xmax=3.55,
  xtick={1,2,3},xticklabels={E1,E2,E3},
  ytick={0,.25,.5,.75,1},ylabel={Mission completion},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},tick style={black!50},tick align=outside,
  ymajorgrids,grid style={black!10,line width=.3pt},
  legend to name=event-comparison-legend,legend columns=4,
  legend style={draw=none,font=\footnotesize,/tikz/every even column/.append style={column sep=4mm}},
  error bars/y dir=both,error bars/y explicit,
  error bars/error bar style={draw=black!70,line width=.55pt},error bars/error mark options={draw=black!70,mark size=2pt}]
__COMP__
\end{axis}
\end{tikzpicture}}\hfill
\subfloat[Reconfiguration response time (lower is better)\label{fig:event-response}]{%
\begin{tikzpicture}
\begin{axis}[
  width=.47\textwidth,height=5.8cm,
  ybar,bar width=9pt,ymin=0,ymax=2.2,xmin=.45,xmax=3.55,
  xtick={1,2,3},xticklabels={E1,E2,E3},ytick={0,.5,1,1.5,2},
  ylabel={Response time (simulation units)},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},tick style={black!50},tick align=outside,
  ymajorgrids,grid style={black!10,line width=.3pt},
  error bars/y dir=both,error bars/y explicit,
  error bars/error bar style={draw=black!70,line width=.55pt},error bars/error mark options={draw=black!70,mark size=2pt}]
__RESP__
\node[anchor=north west,font=\scriptsize,text=black!70,align=left]
  at (rel axis cs:.03,.97) {SD: no reconfiguration};
\end{axis}
\end{tikzpicture}}

\vspace{1mm}
\pgfplotslegendfromname{event-comparison-legend}
\caption{Event-specific comparison over the repeated runs. Bars show means; error
bars denote one standard deviation. Static design does not reconfigure and is
therefore absent from panel (b). Every bar is read from
\texttt{results/raw/main.csv}.}\label{fig:event-comparison}
\end{figure*}
"""
    body = body.replace("__COMP__", "\n".join(comp_plots)).replace("__RESP__", "\n".join(resp_plots))
    (OUT / "fig_events.tex").write_text(body, encoding="utf-8")


def fig_robust(rob):
    if not rob:
        return
    order = [m for m in ("SD", "RBA", "RD", "SDMRE")
             if any(m in v for v in rob["levels"].values())]
    marks = {"SD": "square*", "RBA": "triangle*", "RD": "diamond*", "SDMRE": "o"}
    plots = []
    for m in order:
        plots.append(
            "\\addplot+[draw=%s,mark=%s,mark size=1.6pt,line width=.9pt,"
            "error bars/.cd,y dir=both,y explicit] %s;\n\\addlegendentry{%s}"
            % (COLOR[m], marks[m], table(f"robust_{m}", "loss", "mean", "sd"), m))
    body = r"""\begin{figure*}[!t]
\centering
\subfloat[Completion against the fraction removed\label{fig:robust-levels}]{%
\begin{tikzpicture}
\begin{axis}[
  width=.47\textwidth,height=5.4cm,
  xmin=8,xmax=52,ymin=0,ymax=1.0,
  xlabel={Capability removed (\%)},ylabel={Mission completion},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},
  ymajorgrids,grid style={black!10,line width=.3pt},
  legend style={draw=none,font=\footnotesize,at={(0.02,0.02)},anchor=south west},
  error bars/y dir=both,error bars/y explicit,
  error bars/error bar style={draw=black!70,line width=.5pt},error bars/error mark options={draw=black!70,mark size=1.5pt}]
__PLOTS__
\end{axis}
\end{tikzpicture}}\hfill
\subfloat[Paired difference SDMRE $-$ RBA with its 95\% interval\label{fig:robust-diff}]{%
\begin{tikzpicture}
\begin{axis}[
  width=.47\textwidth,height=5.4cm,
  xmin=8,xmax=52,ymin=-0.03,ymax=0.03,
  xlabel={Capability removed (\%)},ylabel={Paired difference},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},
  ymajorgrids,grid style={black!10,line width=.3pt},
  error bars/y dir=both,error bars/y explicit,
  error bars/error bar style={draw=seriesSDMRE,line width=.6pt},
  error bars/error mark options={draw=seriesSDMRE,mark size=1.6pt}]
\addplot[black!55,dashed,line width=.5pt,forget plot] coordinates {(8,0) (52,0)};
\addplot+[draw=seriesSDMRE,mark=*,mark size=1.7pt,line width=.8pt,
  error bars/.cd,y dir=both,y explicit] table[x=loss,y=diff,y error=err]
  {../c2adapt/results/figures/data/robust_diff.dat};
\end{axis}
\end{tikzpicture}}

\caption{Robustness to capability loss. (a) Completion against the fraction of the
inventory removed; points are means and the bars are one standard deviation.
(b) Paired difference between the proposed method and rule-based adaptation at
each level, with the interval of the paired difference; every interval contains
zero, which is why the robustness study is reported as no measurable separation
rather than as an advantage. Both panels are drawn from
\texttt{results/raw/robustness.csv}.}\label{fig:robustness}
\end{figure*}
"""
    (OUT / "fig_robust.tex").write_text(body.replace("__PLOTS__", "\n".join(plots)), encoding="utf-8")


def fig_scale(sc):
    if not sc:
        return
    order = [m for m in ("SD", "SDMRE") if m in sc]
    plots = []
    for m in order:
        key = m.replace("-", "")
        plots.append(
            "\\addplot[name path=%s_p25,draw=none,forget plot] %s;\n"
            "\\addplot[name path=%s_p75,draw=none,forget plot] %s;\n"
            "\\addplot[%s!22,forget plot] fill between[of=%s_p25 and %s_p75];\n"
            "\\addplot+[draw=%s,mark=*,mark size=1.7pt,line width=.9pt] %s;\n"
            "\\addlegendentry{%s}"
            % (key, table(f"scale_{m}", "cells", "p25"),
               key, table(f"scale_{m}", "cells", "p75"),
               COLOR[m], key, key,
               COLOR[m], table(f"scale_{m}", "cells", "median"), m))
    body = r"""\begin{figure}[!t]
\centering
\begin{tikzpicture}
\begin{axis}[
  width=\columnwidth,height=5.2cm,
  xmode=log,ymode=log,
  xlabel={Number of capability cells},ylabel={Run time per scenario (s)},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},
  ymajorgrids,xmajorgrids,grid style={black!10,line width=.3pt},
  legend style={draw=none,font=\footnotesize,at={(0.02,0.98)},anchor=north west}]
__PLOTS__
\end{axis}
\end{tikzpicture}
\caption{Median run time per scenario against inventory size on logarithmic axes;
the shaded band spans the interquartile range of the same runs. The statistic is
the one used in Table~\ref{tab:scale}, and the fitted exponents are reported
there.}\label{fig:scale}
\end{figure}
"""
    (OUT / "fig_scale.tex").write_text(body.replace("__PLOTS__", "\n".join(plots)), encoding="utf-8")


def fig_budget(bud):
    if not bud:
        return
    order = [m for m in ("SDMRE", "NSGA-II", "greedy") if m in bud]
    marks = {"SDMRE": "o", "NSGA-II": "square*", "greedy": "triangle*"}
    plots = []
    for m in order:
        plots.append(
            "\\addplot+[draw=%s,mark=%s,mark size=1.6pt,line width=.9pt] %s;\n"
            "\\addlegendentry{%s}"
            % (COLOR.get(m, "cubeGold"), marks.get(m, "o"),
               table(f"budget_{m}", "evals", "mean"), m))
    body = r"""\begin{figure}[!t]
\centering
\begin{tikzpicture}
\begin{axis}[
  width=\columnwidth,height=5.2cm,
  xmode=log,
  xlabel={Objective evaluations},ylabel={Mission completion},
  tick label style={font=\footnotesize},label style={font=\footnotesize},
  axis lines*=left,axis line style={black!60,line width=.5pt},
  ymajorgrids,xmajorgrids,grid style={black!10,line width=.3pt},
  legend style={draw=none,font=\footnotesize,at={(0.98,0.02)},anchor=south east}]
__PLOTS__
\end{axis}
\end{tikzpicture}
\caption{Completion against the evaluation budget. The horizontal axis is the
number of objective evaluations actually performed, so the three searches are
compared at comparable cost rather than at comparable parameter values.}
\label{fig:budget}
\end{figure}
"""
    (OUT / "fig_budget.tex").write_text(body.replace("__PLOTS__", "\n".join(plots)), encoding="utf-8")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
    fig_events(data.get("main"))
    fig_robust(data.get("robustness"))
    fig_scale(data.get("scale"))
    fig_budget(data.get("budget"))
    print("figures:", sorted(p.name for p in OUT.glob("*.tex")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
