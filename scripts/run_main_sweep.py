"""Run the full 300-seed sweep for one method, in chunks.

Each chunk is a separate process pool, so a chunk that dies does not take the
rest of the sweep with it; the CSV is appended after every chunk.

    python scripts/run_main_sweep.py SDMRE --chunk 50 --workers 2
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

method = sys.argv[1]
chunk = int(sys.argv[sys.argv.index("--chunk") + 1]) if "--chunk" in sys.argv else 50
workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 2
total = int(sys.argv[sys.argv.index("--total") + 1]) if "--total" in sys.argv else 300
start_at = int(sys.argv[sys.argv.index("--start") + 1]) if "--start" in sys.argv else 0

t0 = time.perf_counter()
for start in range(start_at, total, chunk):
    stop = min(total, start + chunk)
    cmd = [PY, "-u", "-X", "utf8", str(ROOT / "scripts" / "run_main_slice.py"),
           method, str(start), str(stop), str(workers)]
    res = subprocess.run(cmd, cwd=str(ROOT), check=False,
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    if res.stdout:
        print(res.stdout.rstrip(), flush=True)
    if res.returncode != 0:
        print(f"[{method}] chunk {start} failed rc={res.returncode}", flush=True)
        print((res.stderr or "")[-800:], flush=True)
    print(f"[{method}] chunk {start}-{stop - 1} done at "
          f"{time.perf_counter() - t0:.0f}s", flush=True)
print(f"[{method}] sweep finished in {time.perf_counter() - t0:.0f}s", flush=True)
