"""Package results and the Windows one-click replay without local machine settings."""
import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from amide_review_summary import DESIGNS, read


ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skill/synthesis-report")


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def package(root, plan):
    with TemporaryDirectory(dir=root) as tmp:
        base = Path(tmp) / "bundle"
        data = base / "data"
        data.mkdir(parents=True)
        inputs = {}
        count = 0
        for phase in plan["phases"]:
            name = phase["name"]
            for path in sorted((root / name).glob("*.json")):
                dest = data / name / path.name
                dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(path, dest)
                inputs[dest.relative_to(data).as_posix()] = hashlib.sha256(dest.read_bytes()).hexdigest()
                count += int(path.name.startswith("r") and "-t" in path.name)
        total = sum(p["seeds"] * len(DESIGNS) for p in plan["phases"])
        public = {key: plan[key] for key in ("archive_sha256", "phases", "trees")}
        # Final snapshot shares the timestamp and status of the supervisor's validated output.
        summary = read(root / "summary.json")
        ready = count == total and summary["state"] == "최종 검증 완료"
        write(data / "snapshot.json", {"plan": public, "as_of": summary["updated_at"],
              "state": summary["state"] if ready else "중간 집계", "completed": count, "inputs": inputs})
        files = [Path("methods") / n for n in ("amide_review_document.py", "amide_review_snapshot.py",
                 "amide_review_summary.py", "amide_holdouts.md")]
        files.extend(SKILL / "scripts" / n for n in ("bootstrap.ps1", "report-requirements.txt",
                     "export_portable_pdf.py", "fresh_report.py", "condition_labels.py"))
        files.extend(p.relative_to(ROOT) for p in (ROOT / SKILL / "assets/fonts").iterdir() if p.is_file())
        files.append(Path("skill/amide-review/SKILL.md"))
        for name in files:
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        (base / "run-amide-review.cmd").write_bytes(
            b'@echo off\r\ncd /d "%~dp0"\r\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File '
            b'"%~dp0skill\\synthesis-report\\scripts\\bootstrap.ps1" -AmideReview\r\n'
            b'set "RC=%errorlevel%"\r\nif not defined REPORT_NONINTERACTIVE pause\r\nexit /b %RC%\r\n')
        runner = [plan["document_python"], "-c",
                  "from pathlib import Path; import sys,json; sys.path.insert(0,'methods'); "
                  "from amide_review_snapshot import rebuild; print(json.dumps(rebuild(Path.cwd(),False)[1]))"]
        result = subprocess.run(runner, cwd=base, capture_output=True, check=True, timeout=180)
        expected = json.loads(result.stdout)
        if ready and any(hashlib.sha256((root / name).read_bytes()).hexdigest() != h for name,h in expected.items()):
            raise ValueError("Portable snapshot differs from the final supplementary report")
        write(data / "expected.json", expected)
        staged = Path(tmp) / "snapshot.zip"
        with ZipFile(staged, "w", ZIP_DEFLATED) as archive:
            for path in sorted(base.rglob("*")):
                rel = path.relative_to(base)
                if path.is_file() and rel.parts[0] != "runs" and "__pycache__" not in rel.parts:
                    archive.write(path, rel.as_posix())
        unpacked = Path(tmp) / "fresh"
        with ZipFile(staged) as archive:
            archive.extractall(unpacked)
        subprocess.run([plan["document_python"], "methods/amide_review_snapshot.py"],
                       cwd=unpacked, capture_output=True, check=True, timeout=180)
        destination = root / ("아마이드_최종_재현.zip" if ready else "아마이드_중간_재현.zip")
        os.replace(staged, destination)
        return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root.resolve()
    print(package(root, read(root / "plan.json")))
