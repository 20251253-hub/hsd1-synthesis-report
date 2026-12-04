"""Keep the local overnight calculation and its morning summary up to date."""

import ctypes
import json
import subprocess
import sys
import time
import traceback
from datetime import datetime

import psutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    status_file = ROOT / "overnight_status.json"
    deadline_text = json.loads(status_file.read_bytes())["deadline"]
    deadline = datetime.fromisoformat(deadline_text).timestamp()
    restarts = 0
    last_snapshot = None
    # A temporary Windows power request keeps an unattended local computation running.
    # Windows releases this automatically when this process exits.
    set_state = ctypes.windll.kernel32.SetThreadExecutionState
    set_state(0x80000001)
    try:
        while True:
            try:
                state = json.loads(status_file.read_bytes())
                files = [status_file, *ROOT.glob("benchmark_*.csv"), *ROOT.glob("evaluation*/*.json"),
                         *ROOT.glob("input_sensitivity_*.json"), ROOT/"structure_audit.json",
                         *ROOT.glob("stereo_sensitivity/comparison.json"),
                         *ROOT.glob("search_runs/CHEMBL*.json")]
                snapshot = tuple(sorted((f.name,f.stat().st_mtime_ns) for f in files
                                        if f.name != "condition_agreement.json" and f.exists()))
                if snapshot != last_snapshot or time.time() >= deadline:
                    subprocess.run([sys.executable, str(ROOT/"report.py")],cwd=ROOT,check=True,timeout=120)
                    last_snapshot = snapshot
                if time.time() >= deadline or state["phase"] in ("finished_by_deadline","comparison_matrix_complete"):
                    break
                try:
                    process = psutil.Process(state["pid"])
                    alive = any(arg.endswith("overnight.py") for arg in process.cmdline()) and process.is_running()
                except psutil.NoSuchProcess:
                    alive = False
                if not alive and restarts < 2 and deadline-time.time() > 900:
                    with (ROOT/"recovery.log").open("a",encoding="utf8") as log:
                        subprocess.Popen([sys.executable,"overnight.py",deadline_text],cwd=ROOT,stdout=log,stderr=log)
                    restarts += 1
            except Exception:
                with (ROOT/"watch_errors.log").open("a",encoding="utf8") as log:
                    log.write(traceback.format_exc()+"\n")
            if time.time() >= deadline:
                break
            time.sleep(min(60,max(1,deadline-time.time())))
    finally:
        set_state(0x80000000)


if __name__ == "__main__":
    main()
