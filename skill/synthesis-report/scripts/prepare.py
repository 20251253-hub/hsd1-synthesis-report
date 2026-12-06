"""Verify archived results and rebuild the small evidence packet for Solar."""
import csv
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "experiment"
EV = EXP / "evaluation-3f08554b06f0"
TABLES = ROOT / "report/tables"
MAIN = "CHEMBL4909099"


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_table(name, data):
    with (TABLES/name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def forward(node):
    for reaction in node.get("children", []):
        children = reaction["children"]
        for child in children:
            yield from forward(child)
        yield ".".join(c["smiles"] for c in children) + ">>" + node["smiles"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_docking_scores(finalists):
    columns = (("affinity","minimizedAffinity"), ("cnn_pose_score","CNNscore"), ("cnn_affinity","CNNaffinity"))
    for candidate in finalists:
        path = ROOT/candidate["pose_sdf"]
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == candidate["pose_sha256"], f"{path.name}: pose file hash mismatch")
        poses = [dict(re.findall(r"^>\s*<([^>]+)>[^\r\n]*\r?\n([^\r\n]+)",record,re.M))
                 for record in data.decode("utf-8").split("$$$$") if record.strip()]
        require(len(poses) == int(candidate["nposes"]), f"{path.name}: pose count mismatch")
        first = poses[0]
        require(float(first["CNNscore"]) == max(float(p["CNNscore"]) for p in poses),
                f"{path.name}: first pose does not have the highest CNNscore")
        require(all(float(first[field]) == float(candidate[col]) for col,field in columns),
                f"{path.name}: docking table differs from the first pose")


def reaction_parts(smiles):
    return [sorted(side.split(".")) for side in smiles.split(">>")]


def check_evaluations(folder, steps):
    wanted = [(s["id"], s["step"], s["smiles"]) for s in steps]
    ask = read(folder/"askcos.json")
    bert, drfp = [read(folder/name) for name in ("yieldbert.json", "drfp.json")]
    for result in (ask, bert["steps"], drfp["steps"]):
        actual = [(s["id"], s["step"], s["smiles"]) for s in result]
        require(actual == wanted, f"{folder.name}: candidate, reaction or order mismatch")
    reactions = [reaction_parts(r["rxn_smiles"]) for r in rows(folder/"parrot.csv") if r["top-k"]=="top-1"]
    require(reactions == [reaction_parts(s["smiles"]) for s in steps], f"{folder.name}: Parrot reaction mismatch")
    return ask, bert, drfp


def compare_parrot_batches():
    folder = EXP/"parrot_batch_check"
    record = read(folder/"repeat.json")
    combined_file = folder/"combined_29.csv"
    digest = hashlib.sha256(combined_file.read_bytes()).hexdigest()
    require(digest == record["combined_sha256"] == record["combined_repeat_sha256"], "Combined Parrot repeat mismatch")
    original = []
    for group in record["original_group_repeat"]:
        source = EXP/"branch_review"/group["group"]/"parrot.csv"
        require(hashlib.sha256(source.read_bytes()).hexdigest() == group["reference_sha256"] == group["repeat_sha256"],
                "Original Parrot group repeat mismatch")
        original.extend(rows(source))
    combined = rows(combined_file)
    require(len(original) == len(combined), "Parrot group size mismatch")
    ingredients = ("catalyst1","solvent1","solvent2","reagent1","reagent2")
    top1 = top1_matched = top3 = top3_matched = all_matched = 0
    for a,b in zip(original,combined):
        require((a["rxn_smiles"],a["top-k"]) == (b["rxn_smiles"],b["top-k"]), "Parrot reaction or rank order changed")
        same = all(a[k] == b[k] for k in ingredients)
        all_matched += same
        if a["top-k"] == "top-1":
            top1 += 1
            top1_matched += same
        if a["top-k"] in ("top-1","top-2","top-3"):
            top3 += 1
            top3_matched += same
    return {"groups":len(record["original_group_repeat"]),"alternative_reactions":top1,"top1_matched":top1_matched,
            "top3_rows":top3,"top3_matched":top3_matched,"all_rows":len(combined),"all_matched":all_matched}


def validate_searches(trials, finalists):
    inputs = {c["id"]:c["smiles"] for c in finalists}
    returned = {cid:0 for cid in inputs}
    distinct = {cid:set() for cid in inputs}
    main_leaves = {}
    for trial in trials:
        run = read(EXP/"search_runs"/trial["file"])
        config, routes = run["settings"], run["routes"]
        cid = trial["id"]
        require(config["smiles"] == inputs[cid] and all(str(config[k]) == trial[k] for k in
                ("id","policy","depth","seed","iterations","seconds")), trial["file"])
        solved = []
        for route in routes:
            reactions = route["forward_reactions"]
            digest = hashlib.sha256("\n".join(sorted(reactions)).encode()).hexdigest()
            leaves = route["leaves"]
            complete = bool(reactions and leaves and all(leaf["in_stock"] for leaf in leaves))
            require(route["signature"] == digest and route["solved"] == complete, trial["file"])
            if complete:
                solved.append(digest)
                if cid == MAIN:
                    leaf_set = frozenset(leaf["smiles"] for leaf in leaves)
                    prior = main_leaves.setdefault(digest, (leaf_set, len(reactions)))
                    require(prior == (leaf_set, len(reactions)), "Inconsistent leaves for the same reaction set")
        require(len(routes)==int(trial["returned"]) and len(solved)==int(trial["solved_returned"])
                and len(set(solved))==int(trial["unique_solved"]), trial["file"])
        returned[cid] += len(routes)
        distinct[cid].update(solved)
    counts = {cid:{"returned":returned[cid], "distinct_solved_reaction_sets":len(distinct[cid])} for cid in inputs}
    return counts, main_leaves


def main():
    TABLES.mkdir(parents=True, exist_ok=True)
    inputs = read(EXP/"inputs.json")
    require(hashlib.sha256((EXP/inputs["source"]).read_bytes()).hexdigest() == inputs["sha256"], "Finalist CSV hash mismatch")
    finalists = rows(EXP/"finalists.csv")
    verify_docking_scores(finalists)
    trials = rows(EXP/"search_comparison.csv")
    steps = read(EV/"steps.json")
    listed = [t["file"] for t in trials]
    require(len(set(listed)) == len(listed) and set(listed)=={p.name for p in (EXP/"search_runs").glob("*.json")},
            "Trial index does not cover every unique search output")
    search_audit, main_leaves = validate_searches(trials, finalists)
    reference = next(s for s in steps if s["id"] == MAIN and s["step"] == 1)
    stock = {}
    archived = {row["stock_leaf"]: row for row in read(EXP/"stock_sensitivity.json") if row["id"] == MAIN}
    for leaf in reference["smiles"].split(">>")[0].split("."):
        lengths = [n for leaves, n in main_leaves.values() if leaf not in leaves]
        stock[leaf] = {"avoiding": len(lengths), "shortest": min(lengths, default=None)}
        row = archived[leaf]
        require((len(lengths), stock[leaf]["shortest"], len(main_leaves)) ==
                (row["routes_avoiding_leaf"], row["min_steps_avoiding_leaf"], row["distinct_solved_routes"]),
                "Stock sensitivity differs from archived search results")
    require(len(trials) == read(EXP/"overnight_status.json")["completed_this_run"], "Run count mismatch")
    candidates = []
    for c in finalists:
        cid = c["id"]
        seq = [s for s in steps if s["id"] == cid]
        data = read(EXP/seq[0]["route_file"])
        index = seq[0]["route_index"]
        tree = data["routes"][index]
        actual = tree.get("forward_reactions") if "forward_reactions" in tree else list(forward(tree))
        solved = tree["solved"] if "solved" in tree else index in data["solved_route_indices"]
        require(solved and actual == [s["smiles"] for s in seq], cid + " route mismatch")
        sample = [t for t in trials if t["id"] == cid]
        candidates.append(dict(id=cid, smiles=c["smiles"], steps=len(seq), solved_runs=sum(int(t["solved_returned"])>0 for t in sample),
                               total_runs=len(sample), source=seq[0]["route_file"], route_index=index))
    ask, bert, drfp = check_evaluations(EV, steps)
    groups = []
    for r in rows(EV/"parrot.csv"):
        if r["top-k"] == "top-1":
            groups.append([])
        groups[-1].append(r)
    agreement = read(EV/"condition_agreement.json")
    require(len(groups) == len(steps) == len(agreement), "Condition batch size mismatch")
    cond, yields = [], []
    for s, a, group, match, b, d in zip(steps, ask, groups, agreement, bert["steps"], drfp["steps"]):
        require((s["id"],s["step"]) == (match["id"],match["step"]) and len(a["proposals"]) == match["askcos_candidates"]
                and len(group) == match["parrot_candidates"], "Condition rows do not match")
        for rank, pred in enumerate(a["proposals"][:3],1):
            comps = [x["smi_or_name"] for x in pred["agents"] if x.get("role") != "REACTANT"]
            cond.append(dict(id=s["id"],step=s["step"],model="ASKCOS FP",rank=rank,components=" | ".join(comps),
                             temperature_K=pred["temperature"],score=pred["score"]))
        for rank, pred in enumerate(group[:3],1):
            comps = [k+"="+pred[k] for k in ("catalyst1","solvent1","solvent2","reagent1","reagent2") if pred[k]]
            cond.append(dict(id=s["id"],step=s["step"],model="Parrot",rank=rank,components=" | ".join(comps),
                             temperature_K="",score=pred["scores"]))
        require(b["reportable_yield_percent"] is None and d["reportable_yield_percent"] is None, "Unexpected reportable yield")
        yields.append(dict(id=s["id"],step=s["step"],yieldbert_diagnostic=b["diagnostic_output_percent"],
                           drfp_diagnostic=d["diagnostic_output_percent"],reportable_yield="미확정"))
    batches = []
    for flag in sorted((EXP/"branch_review").glob("*/done.json")):
        reactions = read(flag.parent/"steps.json")
        check_evaluations(flag.parent, reactions)
        require(read(flag)["verified_steps"] == len(reactions), f"{flag.parent.name}: incorrect batch count")
        batches.append(len(reactions))
    packet = dict(main_candidate=MAIN,candidates=candidates,selected_steps=steps,archived_route_counts=search_audit,
                  main_stock_alternatives=stock,
                  additional_steps_by_batch=batches,successful_searches=sum(c["solved_runs"] for c in candidates),
                  total_searches=len(trials),top3_overlap=agreement,yield_diagnostics=yields,parrot_batch_comparison=compare_parrot_batches(),
                  test_metrics={key:{f:data[f] for f in ("test_count","test_mae_points","test_r2")}
                                for key,data in [("Yield-BERT",bert),("DRFP-RF",drfp)]},
                  input_sensitivity={k:read(EXP/f"input_sensitivity_{k}.json") for k in ("bert","drfp")})
    write_table("candidates.csv",candidates)
    write_table("route_steps.csv",steps)
    write_table("conditions_top3.csv",cond)
    write_table("yield_diagnostics.csv",yields)
    with (ROOT/"report/evidence.json").open("w",encoding="utf-8",newline="\n") as stream:
        stream.write(json.dumps(packet,ensure_ascii=False,indent=2)+"\n")
    print(f"Verified {len(trials)} searches, {len(steps)} representative steps and {sum(batches)} additional reactions.")


if __name__=="__main__":
    main()
