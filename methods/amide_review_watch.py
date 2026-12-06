"""Supervise the finite Windows review campaign. Resume from atomic per-split records."""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from zipfile import ZipFile

from amide_review_summary import DESIGNS, read, report, save
from amide_review_package import package


ROOT=Path(__file__).resolve().parents[1]
HIDDEN=subprocess.CREATE_NO_WINDOW


def dump(path,data):
    save(path,json.dumps(data,ensure_ascii=False,indent=2)+"\n")


def now():
    return datetime.now().astimezone()


def active(pid,phase):
    if not pid:return False
    # Confirm both PID and command line before adopting a process after a restart.
    probe=subprocess.run(["powershell.exe","-NoProfile","-Command",
        f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}' -ErrorAction SilentlyContinue).CommandLine"],
        capture_output=True,creationflags=HIDDEN,timeout=20)
    cmd=probe.stdout.decode(errors="replace").replace("\\","/").lower()
    return "amide_holdouts.py" in cmd and f"overnight/{phase.lower()}" in cmd


def start(root,plan,phase):
    name=phase["name"]; rel=Path("runs")/"overnight"
    seeds=range(phase["start_seed"],phase["start_seed"]+phase["seeds"])
    args=[sys.executable,"-u","methods/amide_holdouts.py",str(rel/"amide-study.zip"),str(rel/name),
          "--radius",str(phase["radius"]),"--trees",str(plan["trees"]),"--jobs",str(plan["jobs_per_worker"]),
          "--row-policy",phase["policy"],"--deadline",plan["deadline"],"--seeds",*map(str,seeds)]
    with (root/f"{name}.log").open("ab") as out,(root/f"{name}.err.log").open("ab") as err:
        proc=subprocess.Popen(args,cwd=ROOT,stdout=out,stderr=err,creationflags=HIDDEN)
    return proc.pid


def build_document(root,plan):
    subprocess.run([plan["document_python"],str(ROOT/"methods/amide_review_document.py"),str(root)],
                   cwd=ROOT,check=True,creationflags=HIDDEN,timeout=120)


def replay(root,plan):
    from tempfile import TemporaryDirectory
    stamp=now().strftime("%Y%m%d-%H%M%S")
    with TemporaryDirectory(prefix="amide-zip-replay-") as tmp:
        base=Path(tmp); archive=base/"github.zip"
        provenance="GitHub ZIP downloaded at audit"
        with archive.open("wb") as stream:
            result=subprocess.run([plan["gh"],"api",f"repos/{plan['repo']}/zipball/{plan['release_commit']}"],
                                  stdout=stream,stderr=subprocess.PIPE,timeout=120,creationflags=HIDDEN)
        if result.returncode:
            archive=root/"submission.zip"
            if hashlib.sha256(archive.read_bytes()).hexdigest()!=plan["archive_zip_sha256"]:
                raise ValueError("Fallback archive checksum mismatch")
            provenance="previously downloaded, checksum-verified GitHub ZIP"
        with ZipFile(archive) as z:
            for member in z.namelist():
                if not (base/member).resolve().is_relative_to(base.resolve()):
                    raise ValueError("Invalid archive path")
            z.extractall(base)
        checkout,=[p for p in base.iterdir() if p.is_dir()]
        env=dict(os.environ);env.pop("UPSTAGE_API_KEY",None)
        env.update(REPORT_NONINTERACTIVE="1",REPORT_TOOLS_DIR=str(base/"clean-tools"),PYTHONUTF8="1")
        win=Path(os.environ["SystemRoot"])
        env["PATH"]=os.pathsep.join(str(p) for p in (win/"System32",win,win/"System32/WindowsPowerShell/v1.0"))
        with (root/f"replay-{stamp}.log").open("wb") as log:
            subprocess.run([str(win/"System32/cmd.exe"),"/d","/c","run-report.cmd","-Replay"],env=env,
                cwd=checkout,stdout=log,stderr=subprocess.STDOUT,creationflags=HIDDEN,timeout=900,check=True)
        generated,=(p for p in (checkout/"runs").iterdir() if (p/"final.pdf").exists())
        check=read(checkout/"report/verification.json")
        hashes={}
        for n,expected in [(k,check[k.replace("final.","")+"_sha256"]) for k in ("final.pdf","final.docx")]:
            hashes[n]=hashlib.sha256((generated/n).read_bytes()).hexdigest()
            if hashes[n]!=expected or hashes[n]!=plan["submission_hashes"][n]:
                raise ValueError(f"Submission mismatch: {n}")
        if any(hashlib.sha256((generated/n).read_bytes()).hexdigest()!=sha for n,sha in check["artifacts_sha256"].items()):
            raise ValueError("Rebuilt evidence file mismatch")
        return {"checked_at":now().isoformat(timespec="seconds"),"commit":plan["release_commit"],
                "provenance":provenance,"cold_tools_cache":True,"api_called":False,
                "files":hashes,"evidence_files":len(check["artifacts_sha256"])}


def tick(root,plan,memory):
    if (root/"final-manifest.json").exists():
        manifest=read(root/"final-manifest.json")
        if any(hashlib.sha256((root/n).read_bytes()).hexdigest()!=digest for n,digest in manifest["files"].items()):
            raise ValueError("Previously finalized results changed")
        return True
    current=now(); deadline=datetime.fromisoformat(plan["deadline"])
    ready={p["name"]:len(list((root/p["name"]).glob("r*-t*-*.json"))) for p in plan["phases"]}
    target={p["name"]:p["seeds"]*len(DESIGNS) for p in plan["phases"]}
    all_done=ready==target
    stop=current>=deadline
    status="종료 시각 도달 · 최종 검증 미완료" if stop else "계산 및 후속 검증 대기"
    live={}
    for p in plan["phases"]:
        name=p["name"]; state=memory.setdefault(name,{})
        if ready[name]==target[name]:continue
        if active(state.get("pid"),name):
            live[name]=state["pid"]
    for p in plan["phases"]:
        name=p["name"]; state=memory[name]
        if (stop or ready[name]==target[name] or name in live or len(live)>=plan["max_workers"]
                or current<datetime.fromisoformat(p["available"])):continue
        if state.get("started") and current-datetime.fromisoformat(state["started"])<timedelta(minutes=3):continue
        # Skip persistent errors once progress has stalled across three launches.
        attempts=state.get("no_progress_launches",0)+1 if state.get("previous_count")==ready[name] else 1
        if attempts>3:
            state["error"]="같은 지점에서 3회 종료. 오류 로그 확인";continue
        pid=start(root,plan,p);live[name]=pid
        state.update(pid=pid,started=current.isoformat(timespec="seconds"),previous_count=ready[name],no_progress_launches=attempts)
    if live and not stop:status="계산 중 · "+", ".join(live)
    if any(state.get("error") for state in memory.values() if isinstance(state,dict)):
        status+=" · 오류 기록 확인"
    if all_done and not stop and current<datetime.fromisoformat(plan["morning"]):
        status="모델 계산 완료 · 오전 재현 검증 대기"
    summary=report(root,plan,status)
    if summary["completed"]!=sum(ready.values()):
        # A worker may have finished a file between scans. The validated snapshot wins.
        ready={p["name"]:len(list((root/p["name"]).glob("r*-t*-*.json"))) for p in plan["phases"]}
    snapshot=len([p for p in plan["phases"] if ready[p["name"]]==target[p["name"]]])
    if (summary["completed"] and (not (root/"아마이드_후속검증.pdf").exists()
            or snapshot>memory.get("_snapshots",0))):
        build_document(root,plan);memory["_snapshots"]=snapshot
    if (not stop and all_done and current>=datetime.fromisoformat(plan["morning"])
            and not (root/"morning-verification.json").exists()):
        last=memory.get("_audit_attempt")
        if not last or current-datetime.fromisoformat(last)>=timedelta(minutes=15):
            memory["_audit_attempt"]=current.isoformat(timespec="seconds");dump(root/"supervisor-state.json",memory)
            dump(root/"morning-verification.json",replay(root,plan))
    if all_done and (root/"morning-verification.json").exists() and not (root/"final-manifest.json").exists():
        summary=report(root,plan,"최종 검증 완료");build_document(root,plan)
        bundle=package(root,plan)
        names=["summary.json","split_metrics.csv","아마이드_후속검증.docx","아마이드_후속검증.pdf","morning-verification.json",bundle.name]
        dump(root/"final-manifest.json",{"finished":now().isoformat(timespec="seconds"),"completed":summary["completed"],
                "files":{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names}})
        status="최종 검증 완료";stop=True
    dump(root/"supervisor-state.json",memory)
    dump(root/"heartbeat.json",{"checked_at":current.isoformat(timespec="seconds"),"status":status,"workers":live,"completed":ready,"planned":target})
    return stop


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--replay-test",action="store_true")
    args=parser.parse_args();root=args.root.resolve();plan=read(root/"plan.json")
    if args.replay_test:
        dump(root/"replay-smoke.json",replay(root,plan));return
    if root!=(ROOT/"runs/overnight").resolve():raise ValueError("Invalid campaign directory")
    with (root/"supervisor.lock").open("a+b") as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        statefile=root/"supervisor-state.json"
        memory=read(statefile) if statefile.exists() else {}
        if not memory and (root/"primary.pid").exists():
            memory["primary"]={"pid":int((root/"primary.pid").read_text().strip())}
        while True:
            try:
                if tick(root,plan,memory):break
            except Exception:
                with (root/"supervisor-errors.log").open("a",encoding="utf-8") as log:
                    print(now().isoformat(),traceback.format_exc(),file=log)
                if now()>=datetime.fromisoformat(plan["deadline"]):break
            time.sleep(60)


if __name__=="__main__":
    main()
