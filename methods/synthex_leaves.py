"""Run the shipped SynthEx local leaf-completion stage on unresolved precursors."""
import json
import random
from collections import Counter

import numpy as np
from synthex.completion import CompletionBudget
from synthex.integrations.aizynthfinder.completion import AiZynthFinderLeafCompleter
from routes import CONFIG, OUT, save


def missing(tree):
    if not tree.get("children"):
        return set() if tree.get("in_stock") else {tree["smiles"]}
    return {s for r in tree["children"] for child in r["children"] for s in missing(child)}


def main():
    closed=json.loads((OUT/"frontier/closed_tree.json").read_bytes())
    counts=Counter()
    for path in OUT.glob("CHEMBL3471843-*.json"):
        for tree in json.loads(path.read_bytes())["routes"]:
            counts.update(missing(tree))
    chosen=list(dict.fromkeys([closed["missing_precursor"]]+[s for s,_ in counts.most_common(4)]))[:4]
    budget=CompletionBudget(max_transforms=6,iteration_limit=500,time_limit=180,return_first=True)
    planner=AiZynthFinderLeafCompleter(CONFIG,budget=budget)
    results=[]
    for smi in chosen:
        random.seed(9010)
        np.random.seed(9010)
        outcome=planner.search(smi)
        results.append(outcome.model_dump(mode="json"))
        save(OUT/"synthex_leaf_completion.json",{"stage":"local AiZynthFinder leaf completion",
             "full_gemini_workflow_executed":False,"budget":budget.model_dump(),"seed_per_leaf":9010,
             "planned_leaf_count":len(chosen),"results":results})


if __name__=="__main__":
    main()
