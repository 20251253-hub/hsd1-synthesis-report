"""Run one new target with installed repositories, preserving a separate result directory."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import numpy as np
from rdkit import Chem
from rdkit.Chem import Draw
from aizynthfinder.aizynthfinder import AiZynthFinder
from prepare import forward


def main():
    p=argparse.ArgumentParser()
    for key in ("id","smiles","tools-root","output"):
        p.add_argument("--"+key,required=True)
    p.add_argument("--seed",type=int,default=2026)
    args=p.parse_args()
    base=Path(args.tools_root).resolve()
    out=Path(args.output).resolve()
    out.mkdir(exist_ok=False,parents=True)
    config=base/"합성경로/aizynthfinder/public-data/config.yml"
    random.seed(args.seed)
    np.random.seed(args.seed)
    app=AiZynthFinder(configfile=str(config))
    app.stock.select("zinc")
    app.filter_policy.select("uspto")
    app.expansion_policy.select(["uspto","ringbreaker"])
    app.config.search.iteration_limit=200
    app.config.search.time_limit=90
    app.target_smiles=args.smiles
    Draw.MolToFile(Chem.MolFromSmiles(args.smiles),str(out/"target.png"),size=(700,380))
    app.tree_search()
    app.build_routes()
    trees=app.routes.reaction_trees
    index=next((i for i,t in enumerate(trees) if t.is_solved and list(t.reactions())),None)
    records=[t.to_dict() for t in trees]
    def save(name,value):
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    save("routes.json",dict(id=args.id,smiles=args.smiles,seed=args.seed,iteration_limit=200,time_limit_seconds=90,
                            selected_index=index,routes=records,statistics=app.extract_statistics()))
    if index is None:
        print("No complete route under this search budget. See routes.json.")
        return
    save("steps.json",[dict(id=args.id,step=i,smiles=s,route_file="routes.json",route_index=index)
                       for i,s in enumerate(forward(records[index]),1)])
    for mode,subdir in [("askcos","합성조건/context_recommender"),("parrot","합성조건/Parrot"),
                        ("bert","산출율/rxn_yields"),("drfp","산출율/drfp")]:
        repo=base/subdir
        python=repo/(".venv/Scripts/python.exe" if os.name=="nt" else ".venv/bin/python")
        subprocess.run([str(python),str(Path(__file__).with_name("evaluate.py").resolve()),mode,"--output",str(out)],
                       cwd=repo,check=True,env=dict(os.environ,PYTHONUTF8="1",WANDB_MODE="offline"))


if __name__=="__main__":
    main()
