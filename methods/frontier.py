"""Try to close a partial tree by independently planning its last missing precursor."""
import copy
import json
import random
import subprocess

import numpy as np
from rdkit import Chem
from aizynthfinder.aizynthfinder import AiZynthFinder
from aizynthfinder.chem import Molecule
from routes import CONFIG, OUT, forward_steps, save
from overnight import MODELS


def children(mol):
    return [m for reaction in mol.get("children",[]) for m in reaction["children"]]


def leaves(mol):
    if not children(mol):
        yield mol
    for child in children(mol):
        yield from leaves(child)


def graft(mol, missing, subtree):
    if not children(mol) and mol["smiles"] == missing:
        assert Chem.MolToInchiKey(Chem.MolFromSmiles(missing)) == Chem.MolToInchiKey(Chem.MolFromSmiles(subtree["smiles"]))
        return copy.deepcopy(subtree)
    root=copy.deepcopy(mol)
    for r in root.get("children",[]):
        r["children"]=[graft(child,missing,subtree) for child in r["children"]]
    return root


def acyclic(mol, ancestors=()):
    key=Chem.MolToInchiKey(Chem.MolFromSmiles(mol["smiles"]))
    return key not in ancestors and all(acyclic(c,ancestors+(key,)) for c in children(mol))


def main():
    cid="CHEMBL3471843"
    folder=OUT/"frontier"
    folder.mkdir(exist_ok=True)
    candidates={}
    for path in sorted(OUT.glob(cid+"-*.json")):
        for index, tree in enumerate(json.loads(path.read_bytes())["routes"]):
            absent={m["smiles"] for m in leaves(tree) if not m["in_stock"]}
            if len(absent)==1:
                missing=absent.pop()
                candidates.setdefault(missing,[]).append((len(list(forward_steps(tree))),path.name,index,tree))
    ordered=sorted(candidates,key=lambda s:(Chem.MolFromSmiles(s).GetNumHeavyAtoms(),-len(candidates[s]),s))
    planner=AiZynthFinder(configfile=str(CONFIG))
    planner.stock.select("zinc")
    planner.filter_policy.select("uspto")
    planner.expansion_policy.select(["uspto","ringbreaker"])
    planner.config.search.max_transforms=7
    planner.config.search.iteration_limit=2800
    planner.config.search.time_limit=300
    attempts=[]
    for missing in ordered[:16]:
        random.seed(8000); np.random.seed(8000)
        planner.target_smiles=missing
        planner.tree_search()
        planner.build_routes()
        attempts.append({"leaf":missing,"source_tree_count":len(candidates[missing]),
                         "statistics":planner.extract_statistics()})
        save(folder/"attempts.json",attempts)
        for tree in planner.routes.reaction_trees:
            if not tree.is_solved or not list(tree.reactions()):
                continue
            subtree=tree.to_dict()
            for _,source,index,top in sorted(candidates[missing],key=lambda row:row[:3]):
                full=graft(top,missing,subtree)
                stock_ok=all(Molecule(smiles=m["smiles"]) in planner.stock for m in leaves(full))
                if not stock_ok or not acyclic(full):
                    continue
                reactions=list(forward_steps(full))
                save(folder/"closed_tree.json",{"id":cid,"original_file":source,"original_index":index,
                     "missing_precursor":missing,"seed":8000,"subtree":subtree,"assembled_tree":full,
                     "zinc_leaves_verified":True,"acyclic":True,"forward_reactions":reactions})
                ev=OUT/"evaluation-frontier"
                ev.mkdir(exist_ok=True)
                initial=json.loads((OUT/"evaluation/steps.json").read_bytes())
                steps=initial+[{"id":cid,"step":j,"smiles":s,"route_file":"frontier/closed_tree.json",
                                "route_index":0} for j,s in enumerate(reactions,1)]
                save(ev/"steps.json",steps)
                for mode, repo in MODELS.items():
                    work=OUT.parent/repo
                    with (ev/(mode+".log")).open("w",encoding="utf8") as log:
                        subprocess.run([work/".venv/Scripts/python.exe",OUT/"evaluate.py",mode,"--output",ev],
                                       cwd=work,stdout=log,stderr=log,timeout=1200,check=True)
                print("Closed and evaluated",cid,len(reactions),"steps",flush=True)
                return
    print("No acyclic stock-complete graft among the tested precursors",flush=True)


if __name__=="__main__":
    main()
