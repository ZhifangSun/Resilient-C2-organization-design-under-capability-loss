"""c2sim -- capability-cell C2 organization simulator.

A dependency-free (Python standard library only) reference implementation of the
capability cube representation, the organizational generation operator Psi, the
SDMRE adaptation loop, the genetic search, and the baseline designs used in the
manuscript.

Public entry points are re-exported here for convenience.
"""

__version__ = "1.0.0"
__all__ = ["model", "interface", "organization", "supply", "objectives",
           "search", "sdmre", "baselines", "scenario", "sim", "stats", "runner"]
