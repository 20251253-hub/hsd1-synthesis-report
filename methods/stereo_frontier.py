"""Search each explicit stereo target and close a single missing leaf where possible."""
import json
import random
import numpy as np
from rdkit import Chem
from aizynthfinder.aizynthfinder import AiZynthFinder
from aizynthfinder.chem import Molecule
from frontier import acyclic, graft, leaves
from routes import CONFIG, OUT, forward_steps, save


def plan(planner, smiles, iterations, seconds):
    random.seed(5000)
    np.random.seed(5000)
    planner.config.search.iteration_limit=iterations
    planner.config.search.time_limit=seconds
    planner.target_smiles=smiles
    planner.tree_search()
    planner.build_routes()
    return [(t.to_dict(),bool(t.is_solved)) for t in planner.routes.reaction_trees]


def main():
    folder=OUT/"stereo_sensitivity"
    records=json.loads((folder/"comparison.json").read_bytes())
    targets={r["key"]:r for r in records}
    planner=AiZynthFinder(configfile=str(CONFIG))
    planner.stock.select("zinc")
    planner.filter_policy.select("uspto")
    planner.expansion_policy.select(["uspto","ringbreaker"])
    planner.config.search.max_transforms=9
    for key,r in sorted(targets.items(),key=lambda p:-p[1]["matching_docked_poses"]):
        result={"target_key":key,"target":r["isomer"],"poses_matching":r["matching_docked_poses"],"attempts":[]}
        path=folder/("graft-"+key+".json")
        roots=plan(planner,r["isomer"],600,120)
        missing={}
        accepted=None
        for tree,solved in roots:
            if solved:
                accepted=tree
                break
            need={n["smiles"] for n in leaves(tree) if not n["in_stock"]}
            if len(need)==1:
                missing.setdefault(need.pop(),[]).append(tree)
        ordered=sorted(missing,key=lambda s:(Chem.MolFromSmiles(s).GetNumHeavyAtoms(),s))
        for leaf in ordered[:6]:
            if accepted:
                break
            subs=plan(planner,leaf,2800,300)
            result["attempts"].append({"leaf":leaf,"solved_subtrees":sum(s for _,s in subs)})
            save(path,result)
            for sub,solved in subs:
                if not solved:
                    continue
                for tree in missing[leaf]:
                    merged=graft(tree,leaf,sub)
                    if acyclic(merged) and all(Molecule(smiles=n["smiles"]) in planner.stock for n in leaves(merged)):
                        accepted=merged
                        result["grafted_leaf"]=leaf
                        break
                if accepted:
                    break
        if accepted:
            if Chem.MolToInchiKey(Chem.MolFromSmiles(accepted["smiles"]))!=key:
                raise ValueError("Root stereochemistry changed")
            result["route"]=accepted
            result["forward_reactions"]=list(forward_steps(accepted))
        result["complete"]=True
        result["solved"]=bool(accepted)
        save(path,result)


if __name__=="__main__":
    main()
