"""Evaluate the shortest returned complete alternative with a different last transformation."""
import json
import subprocess
from routes import OUT, forward_steps, save
from overnight import MODELS
from report import summarize_conditions


def main():
    folder = OUT/"alternative_routes"
    folder.mkdir(exist_ok=True)
    steps = []
    for path in sorted(OUT.glob("CHEMBL*-2026.json")):
        data = json.loads(path.read_bytes())
        if not data["forward_reactions"]:
            continue
        choices = []
        for i in data["solved_route_indices"]:
            route = list(forward_steps(data["routes"][i]))
            if route and route[-1] != data["forward_reactions"][-1]:
                choices.append((len(route),i,route))
        if choices:
            _, index, route = min(choices)
            for j, rxn in enumerate(route,1):
                steps.append(dict(id=data["id"],step=j,smiles=rxn,route_index=index,route_file=path.name))
    save(folder/"steps.json",steps)
    if not steps:
        return
    for mode in ("askcos","parrot","bert","drfp","askcos_graph"):
        repo = OUT.parent/MODELS["askcos" if mode=="askcos_graph" else mode]
        with (folder/(mode+".log")).open("w",encoding="utf8") as log:
            subprocess.run([repo/".venv/Scripts/python.exe",OUT/"evaluate.py",mode,"--output",folder],
                           cwd=repo,check=True,timeout=1200,stdout=log,stderr=log)
    summarize_conditions(folder)


if __name__ == "__main__":
    main()
