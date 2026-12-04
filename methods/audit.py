"""Check the link from the docking structures to the selected retrosynthesis trees."""
import hashlib
import json
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import Draw
from rdkit.Chem.MolStandardize import rdMolStandardize


ROOT = Path(__file__).resolve().parent


def identities(mol):
    parent = rdMolStandardize.Uncharger().uncharge(rdMolStandardize.FragmentParent(mol))
    return {"raw_inchikey": Chem.MolToInchiKey(mol), "neutral_parent_inchikey": Chem.MolToInchiKey(parent),
            "stereocenters": Chem.FindMolChiralCenters(parent,includeUnassigned=True)}


def audit_inputs():
    inputs = json.loads((ROOT/"inputs.json").read_bytes())
    source = Path(inputs["source"])
    if hashlib.sha256(source.read_bytes()).hexdigest() != inputs["sha256"]:
        raise ValueError("The finalist CSV changed after this run")
    results = []
    for candidate in inputs["candidates"]:
        cid = candidate["id"]
        sdf = source.parents[1]/"docking/poses"/(cid+".sdf")
        with sdf.open("rb") as f:
            poses = list(Chem.ForwardSDMolSupplier(f))
        if not poses or any(p is None for p in poses):
            raise ValueError("Invalid docking SDF: "+cid)
        keys = identities(Chem.MolFromSmiles(candidate["smiles"]))
        pose_keys = [identities(p) for p in poses]
        ref = keys["neutral_parent_inchikey"]
        results.append({"id":cid,"input":keys,"sdf_sha256":hashlib.sha256(sdf.read_bytes()).hexdigest(),
                        "poses":pose_keys,"all_pose_neutral_keys_match":
                        all(p["neutral_parent_inchikey"] == ref for p in pose_keys),
                        "all_pose_connectivities_match":
                        all(p["neutral_parent_inchikey"][:14] == ref[:14] for p in pose_keys)})
    return results


def audit_routes():
    from aizynthfinder.chem import Molecule
    from aizynthfinder.context.stock.queries import InMemoryInchiKeyQuery
    stock = ROOT.parent/"합성경로/aizynthfinder/public-data/zinc_stock.hdf5"
    inventory = InMemoryInchiKeyQuery(str(stock))
    out = []
    for run_file in sorted(ROOT.glob("CHEMBL*.json")):
        data = json.loads(run_file.read_bytes())
        if data["selected_index"] is None:
            continue
        tree = data["routes"][data["selected_index"]]
        root_key = Chem.MolToInchiKey(Chem.MolFromSmiles(tree["smiles"]))
        assert root_key == Chem.MolToInchiKey(Chem.MolFromSmiles(data["smiles"]))
        frontier = [tree]
        leaves = []
        pictures, labels = [], []
        while frontier:
            node = frontier.pop()
            m = Chem.MolFromSmiles(node["smiles"])
            assert m is not None
            children = [c for r in node.get("children",[]) for c in r["children"]]
            frontier.extend(children)
            pictures.append(m)
            labels.append("target" if node is tree else "intermediate" if children else "stock precursor")
            if not children:
                leaves.append({"smiles":node["smiles"],"zinc_key_present":Molecule(smiles=node["smiles"]) in inventory})
        assert all(x["zinc_key_present"] for x in leaves)
        name=data["id"]+"-structures.png"
        Draw.MolsToGridImage(pictures,legends=labels,molsPerRow=2,subImgSize=(420,240)).save(ROOT/name)
        out.append({"id":data["id"],"file":run_file.name,"root_inchikey":root_key,"leaves":leaves,"figure":name})
    return out


if __name__ == "__main__":
    result = {"docking_identity":audit_inputs(),"initial_route_identity_and_stock":audit_routes()}
    (ROOT/"structure_audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    for row in result["docking_identity"]:
        print(row["id"],"poses",len(row["poses"]),"connectivity",row["all_pose_connectivities_match"],
              "full neutral key",row["all_pose_neutral_keys_match"])
