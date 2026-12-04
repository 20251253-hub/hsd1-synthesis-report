"""Bounded policy/depth/seed comparison. Run with the AiZynthFinder interpreter."""

import csv
import hashlib
import itertools
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from routes import CONFIG, OUT, forward_steps, save

RUNS = OUT / "search_runs"
INPUTS = json.loads((OUT / "inputs.json").read_bytes())["candidates"]
MODELS = {"askcos": "합성조건/context_recommender", "parrot": "합성조건/Parrot",
          "bert": "산출율/rxn_yields", "drfp": "산출율/drfp"}


def search(spec, path):
    import random
    import numpy as np
    from aizynthfinder.aizynthfinder import AiZynthFinder

    seed, depth, policy = spec["seed"], spec["depth"], spec["policy"]
    random.seed(seed)
    np.random.seed(seed)
    app = AiZynthFinder(configfile=str(CONFIG))
    app.expansion_policy.select(["uspto", "ringbreaker"] if policy == "both" else ["uspto"])
    app.stock.select("zinc")
    app.filter_policy.select("uspto")
    search_config = app.config.search
    search_config.max_transforms = depth
    search_config.iteration_limit = spec["iterations"]
    search_config.time_limit = spec["seconds"]
    app.target_smiles = spec["smiles"]
    app.tree_search()
    app.build_routes()
    routes = []
    for tree in app.routes.reaction_trees:
        reactions = list(forward_steps(tree.to_dict()))
        leaves = [{"smiles": m.smiles, "in_stock": bool(m in app.stock)} for m in tree.leafs()]
        routes.append({"solved": bool(tree.is_solved and reactions), "forward_reactions": reactions,
                       "leaves": leaves, "signature": hashlib.sha256("\n".join(sorted(reactions)).encode()).hexdigest()})
    save(path, {"settings": spec, "statistics": app.extract_statistics(), "routes": routes})


def summarize():
    summaries = []
    selections = {}
    for path in sorted(RUNS.glob("CHEMBL*.json")):
        data = json.loads(path.read_bytes())
        spec, routes = data["settings"], data["routes"]
        solved = [r for r in routes if r["solved"]]
        summaries.append({**{k: spec[k] for k in ("id","policy","depth","seed","iterations","seconds")},
                          "nodes": data["statistics"]["number_of_nodes"], "returned": len(routes),
                          "solved_returned": len(solved), "unique_solved": len({r["signature"] for r in solved}),
                          "min_steps": min((len(r["forward_reactions"]) for r in solved), default=""),
                          "file": path.name})
        for index, route in enumerate(routes):
            if route["solved"]:
                key = (len(route["forward_reactions"]), path.name, index)
                if spec["id"] not in selections or key < selections[spec["id"]][0]:
                    selections[spec["id"]] = (key, route)
    if summaries:
        dest = OUT / "search_comparison.csv"
        tmp = dest.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=summaries[0])
            writer.writeheader()
            writer.writerows(summaries)
        tmp.replace(dest)
    return selections


def evaluate_new_steps(selected, deadline):
    initial = json.loads((OUT / "evaluation/steps.json").read_bytes())
    by_id = {c["id"]: [s for s in initial if s["id"] == c["id"]] for c in INPUTS}
    for cid, ((length, name, index), route) in selected.items():
        if by_id[cid] and len(by_id[cid]) <= length:
            continue
        by_id[cid] = [{"id": cid, "step": i, "smiles": s, "route_file": "search_runs/" + name,
                      "route_index": index} for i,s in enumerate(route["forward_reactions"],1)]
    steps = [s for seq in by_id.values() for s in seq]
    if [s["smiles"] for s in steps] == [s["smiles"] for s in initial]:
        return
    digest = hashlib.sha256(json.dumps(steps,sort_keys=True).encode()).hexdigest()[:12]
    folder = OUT / ("evaluation-" + digest)
    folder.mkdir(exist_ok=True)
    save(folder / "steps.json", steps)
    outputs = {"askcos":"askcos.json","parrot":"parrot.csv","bert":"yieldbert.json","drfp":"drfp.json"}
    for mode, repo in MODELS.items():
        if (folder / outputs[mode]).is_file():
            continue
        root = OUT.parent / repo
        remaining = int(deadline-time.time())
        if remaining < 15:
            return
        with (folder / (mode + ".log")).open("a",encoding="utf8") as log:
            subprocess.run([root/".venv/Scripts/python.exe",OUT/"evaluate.py",mode,"--output",folder],
                           cwd=root, timeout=min(1200,remaining), check=True, stdout=log, stderr=log)


def main(until):
    deadline = datetime.fromisoformat(until).timestamp()
    RUNS.mkdir(exist_ok=True)
    errors = []
    completed = 0
    status = OUT / "overnight_status.json"
    def update(phase, **items):
        save(status, {"phase":phase,"updated":datetime.now().astimezone().isoformat(),
                      "deadline":until,"pid":os.getpid(),"completed_this_run":completed,"errors":errors,**items})
    def evaluate(selected):
        try:
            evaluate_new_steps(selected,deadline)
        except Exception as exc:
            errors.append({"followup":repr(exc)})
    # Within each replicate every candidate sees both policies and both depths.
    # Start with a quick comparison, then prioritize the initially unresolved candidate.
    for replicate in range(48):
        for candidate, depth, policy in itertools.product(reversed(INPUTS), (6,9), ("uspto","both")):
            remaining = deadline - time.time()
            if remaining < 900:
                evaluate(summarize())
                update("finished_by_deadline")
                return
            seed = 5000 + replicate
            hard = candidate["id"] == "CHEMBL3471843"
            seconds = 90 if replicate == 0 else (420 if hard else 120)
            iterations = 500 if replicate == 0 else (4500 if hard else 1200)
            spec = dict(candidate, depth=depth, policy=policy, seed=seed, seconds=seconds, iterations=iterations)
            path = RUNS / f"{candidate['id']}-{policy}-d{depth}-s{seed}.json"
            if path.exists():
                continue
            update("searching",settings=spec)
            for attempt in range(2):
                try:
                    with (RUNS/"worker.log").open("a",encoding="utf8") as log:
                        subprocess.run([sys.executable,__file__,"worker",json.dumps(spec),str(path)],
                                       stdout=log,stderr=log,timeout=seconds+150,check=True)
                    completed += 1
                    break
                except (OSError,subprocess.SubprocessError) as exc:
                    if attempt:
                        errors.append({"file":path.name,"error":repr(exc)})
            selected = summarize()
            if len(errors) >= 6 and not completed:
                update("failed")
                return
            if selected and (completed == 1 or completed % 4 == 0):
                evaluate(selected)
    evaluate(summarize())
    update("comparison_matrix_complete")


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        search(json.loads(sys.argv[2]),Path(sys.argv[3]))
    else:
        try:
            main(sys.argv[1])
        except Exception:
            (OUT/"overnight_error.txt").write_text(traceback.format_exc(),encoding="utf8")
            raise
