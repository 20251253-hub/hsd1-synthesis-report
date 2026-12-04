import csv
import hashlib
import json
import random
from pathlib import Path

import numpy as np
from aizynthfinder.aizynthfinder import AiZynthFinder


OUT = Path(__file__).resolve().parent
SOURCE = OUT.parents[1] / "딥러닝/experiment/selection/finalists.csv"
CONFIG = OUT.parent / "합성경로/aizynthfinder/public-data/config.yml"


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def forward_steps(mol):
    for reaction in mol.get("children", []):
        precursors = reaction["children"]
        for child in precursors:
            yield from forward_steps(child)
        yield ".".join(child["smiles"] for child in precursors) + ">>" + mol["smiles"]


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        candidates = list(csv.DictReader(stream))
    save(OUT / "inputs.json", {"source": str(SOURCE), "sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                               "candidates": [{"id": c["id"], "smiles": c["smiles"]} for c in candidates]})
    app = AiZynthFinder(configfile=str(CONFIG))
    app.stock.select("zinc")
    app.filter_policy.select("uspto")
    for candidate in candidates:
        candidate_id = candidate["id"]
        app.expansion_policy.select(["uspto", "ringbreaker"])
        for seed, iterations, seconds in [(2026, 200, 90), (2027, 1200, 300)]:
            random.seed(seed)
            np.random.seed(seed)
            app.config.search.iteration_limit = iterations
            app.config.search.time_limit = seconds
            app.target_smiles = candidate["smiles"]
            app.prepare_tree()
            app.tree_search()
            app.build_routes()
            trees = app.routes.reaction_trees
            solved = [i for i, tree in enumerate(trees) if tree.is_solved and list(tree.reactions())]
            selected = solved[0] if solved else None
            routes = [tree.to_dict() for tree in trees]
            result = {"id": candidate_id, "smiles": candidate["smiles"], "seed": seed,
                      "iteration_limit": iterations, "time_limit_seconds": seconds,
                      "statistics": app.extract_statistics(), "solved_route_indices": solved,
                      "selected_index": selected, "routes": routes,
                      "forward_reactions": list(forward_steps(routes[selected])) if solved else []}
            save(OUT / f"{candidate_id}-{seed}.json", result)
            print(candidate_id, seed, "returned", len(trees), "solved", len(solved), flush=True)
            if solved:
                break


if __name__ == "__main__":
    main()
