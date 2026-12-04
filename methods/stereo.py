"""Paired search for explicitly assigned stereoisomers of an unspecified finalist."""
import json
import subprocess
import sys

from rdkit import Chem
from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions
from routes import OUT, save


def main():
    audit = json.loads((OUT / "structure_audit.json").read_bytes())["docking_identity"]
    inputs = json.loads((OUT / "inputs.json").read_bytes())["candidates"]
    folder = OUT / "stereo_sensitivity"
    folder.mkdir(exist_ok=True)
    summary = []
    for candidate, record in zip(inputs, audit):
        assert candidate["id"] == record["id"]
        if record["all_pose_neutral_keys_match"]:
            continue
        mol = Chem.MolFromSmiles(candidate["smiles"])
        poses = [r["neutral_parent_inchikey"] for r in record["poses"]]
        for isomer in EnumerateStereoisomers(mol,options=StereoEnumerationOptions(onlyUnassigned=True,unique=True)):
            smiles = Chem.MolToSmiles(isomer)
            key = Chem.MolToInchiKey(isomer)
            for depth in (6,9):
                for seed in (5000,5001):
                    spec = dict(id=candidate["id"],smiles=smiles,depth=depth,seed=seed,
                                policy="both",seconds=120,iterations=600)
                    path = folder / f"{key}-d{depth}-s{seed}.json"
                    if not path.is_file():
                        subprocess.run([sys.executable,OUT/"overnight.py","worker",json.dumps(spec),path],
                                       check=True,timeout=300)
                    result = json.loads(path.read_bytes())
                    summary.append({"id":candidate["id"],"isomer":smiles,"key":key,
                                    "matching_docked_poses":poses.count(key),"total_poses":len(poses),
                                    "depth":depth,"seed":seed,"returned_solved_count":
                                    sum(r["solved"] for r in result["routes"]),"file":path.name})
                    save(folder/"comparison.json",summary)


if __name__ == "__main__":
    main()
