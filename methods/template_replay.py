"""Reapply every stored reaction template and compare the entire precursor multiset."""
import json
from pathlib import Path
from rdkit import Chem
from aizynthfinder.chem import TreeMolecule, TemplatedRetroReaction
from routes import OUT, save


def canonical(smiles):
    mol=Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(smiles)
    for atom in mol.GetAtoms():
        atom.SetAtomMapNum(0)
    return Chem.MolToSmiles(mol,isomericSmiles=True)


def replay(node):
    for rx in node.get("children",[]):
        for child in rx["children"]:
            yield from replay(child)
        template=rx["metadata"]["template"]
        start=TreeMolecule(parent=None,smiles=node["smiles"])
        retro=TemplatedRetroReaction(start,smarts=template)
        expected=sorted(canonical(m["smiles"]) for m in rx["children"])
        regenerated=[sorted(canonical(m.smiles) for m in group) for group in retro.reactants]
        yield {"target":node["smiles"],"expected_precursors":expected,
               "template_hash":rx["metadata"]["template_hash"],"policy":rx["metadata"]["policy_name"],
               "application_count":len(regenerated),"precursors_reproduced":expected in regenerated}


def main():
    checked=[]
    for path in sorted(OUT.glob("CHEMBL*-2026.json")):
        run=json.loads(path.read_bytes())
        chosen=run["selected_index"]
        if chosen is not None:
            checked.append({"id":run["id"],"source":path.name,"steps":list(replay(run["routes"][chosen]))})
    ext=OUT/"frontier/closed_tree.json"
    if ext.is_file():
        run=json.loads(ext.read_bytes())
        checked.append({"id":run["id"],"source":ext.relative_to(OUT).as_posix(),
                        "steps":list(replay(run["assembled_tree"]))})
    save(OUT/"template_replay.json",checked)
    for case in checked:
        print(case["id"],sum(r["precursors_reproduced"] for r in case["steps"]),len(case["steps"]))


if __name__=="__main__":
    main()
