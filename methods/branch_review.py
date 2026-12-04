"""As new routes accumulate, evaluate recurring steps beyond the representative routes."""
from collections import defaultdict
from datetime import datetime
import json
import subprocess
import time

from overnight import INPUTS, MODELS, OUT
from report import summarize_conditions
from routes import save


def load(path):
    return json.loads(path.read_bytes())


def choose():
    seen=set()
    manifests=[*OUT.glob("evaluation*/steps.json"),*OUT.glob("alternative_routes/steps.json"),
               *OUT.glob("branch_review/batch-*/done.json")]
    for path in manifests:
        data=load(path if path.name=="steps.json" else path.parent/"steps.json")
        seen.update(row["smiles"] for row in data)
    evidence=defaultdict(lambda:defaultdict(dict))
    for path in sorted((OUT/"search_runs").glob("CHEMBL*.json")):
        run=load(path)
        cid=run["settings"]["id"]
        for i,route in enumerate(run["routes"]):
            if route["solved"]:
                for j,smiles in enumerate(route["forward_reactions"],1):
                    if smiles not in seen:
                        evidence[cid][smiles].setdefault(route["signature"],(path,i,j))
    batch=[]
    for c in INPUTS:
        cid=c["id"]
        ranked=sorted(evidence[cid].items(),key=lambda r:(-len(r[1]),r[0]))
        selected=0
        for smiles, sources in ranked:
            if smiles in seen:
                continue
            path,index,step=next(iter(sources.values()))
            batch.append(dict(id=cid,smiles=smiles,step=step,route_file="search_runs/"+path.name,
                              route_index=index,distinct_supporting_routes=len(sources)))
            seen.add(smiles)
            selected+=1
            if selected==2:
                break
    return batch


def evaluate(folder, deadline):
    names={"askcos":"askcos.json","parrot":"parrot.csv","bert":"yieldbert.json","drfp":"drfp.json"}
    for mode,repo in MODELS.items():
        if (folder/names[mode]).is_file():
            continue
        remaining=deadline-time.time()
        if remaining<30:
            raise TimeoutError("Review deadline")
        project=OUT.parent/repo
        with (folder/(mode+".log")).open("a",encoding="utf8") as log:
            subprocess.run([project/".venv/Scripts/python.exe",OUT/"evaluate.py",mode,"--output",folder],
                           cwd=project,check=True,timeout=min(900,remaining),stdout=log,stderr=log)
    summarize_conditions(folder)
    save(folder/"done.json",{"verified_steps":len(load(folder/"steps.json")),
                             "completed":datetime.now().astimezone().isoformat()})


def main():
    out=OUT/"branch_review"
    out.mkdir(exist_ok=True)
    stop=datetime.fromisoformat(load(OUT/"overnight_status.json")["deadline"])
    # The first pass uses today's routes. Later passes inspect fresh results at fixed local hours.
    times=[stop.timestamp()-h*3600 for h in (15,12,9,6,3,1)]
    for idx, target in enumerate(times,1):
        while time.time()<target:
            time.sleep(max(0,min(60,target-time.time())))
        if time.time()>stop.timestamp()-600:
            break
        folder=out/f"batch-{idx}"
        folder.mkdir(exist_ok=True)
        if (folder/"done.json").exists():
            continue
        if not (folder/"steps.json").exists():
            save(folder/"steps.json",choose())
        if not load(folder/"steps.json"):
            save(folder/"done.json",{"verified_steps":0,"note":"No additional unique reaction available"})
            continue
        for attempt in range(2):
            try:
                evaluate(folder,stop.timestamp())
                break
            except (OSError,ValueError,subprocess.SubprocessError,AssertionError) as exc:
                save(folder/"last_error.json",{"attempt":attempt+1,"error":repr(exc)})
                if time.time()+30<stop.timestamp():
                    time.sleep(30)


if __name__=="__main__":
    main()
