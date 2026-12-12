from pathlib import Path
import json
import os
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
# Order matches the instruction-flow matrix.
POINTS = ("03-rename-pool-off", "09-rob-16", "11-rs-4", "13-rs-16",
          "16-lsq-8", "20-early-load-off", "24-recovery-staged")
for key in sys.argv[1:] or POINTS:
    raw = ROOT/"raw"/key
    gate = raw/"result.json"
    while not gate.exists():
        time.sleep(12)
    state = json.loads(gate.read_text(encoding="utf-8"))
    if state.get("status")!="PASS":
        print(f"SKIP {key} {state['status']}", flush=True)
        continue
    # Uses the exact same native toolchain and constraints as the baseline.
    subprocess.run([sys.executable,str(ROOT/"run_experiment.py"),"ppa",key],cwd=ROOT.parents[1],check=False)

