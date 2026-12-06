"""Recompute the published substrate match counts from the authors' Zenodo ZIP."""
import argparse
import csv
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from rdkit import Chem
from rdkit.Chem.MolStandardize import rdMolStandardize


ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=None)
def canonical_parent(smiles):
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None or not mol.GetNumAtoms():
        return None
    parent = rdMolStandardize.FragmentParent(mol)
    return Chem.MolToSmiles(rdMolStandardize.Uncharger().uncharge(parent), isomericSmiles=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Original release archive at doi:10.5281/zenodo.17337589")
    args = parser.parse_args()
    expected = json.loads((ROOT/"experiment/evaluation/amide-literature-check.json").read_bytes())
    data = args.archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected["source_archive_sha256"]:
        raise ValueError("External archive differs from the cited release")
    with ZipFile(io.BytesIO(data)) as outer:
        inner_name, = [n for n in outer.namelist() if Path(n).name == expected["file"]]
        inner = outer.read(inner_name)
    if hashlib.sha256(inner).hexdigest() != expected["cleaned_data_sha256"]:
        raise ValueError("Cleaned Data.zip checksum mismatch")
    # The structure audit assigns the two roles using the carboxylic acid substructure.
    first = json.loads((ROOT/"report/structure_check.json").read_bytes())[0]
    acid, amine = (canonical_parent(first[k]) for k in ("acid_smiles", "protected_amine_smiles"))
    if (acid, amine) != (expected["target_acid"], expected["target_amine"]):
        raise ValueError("Literature query and representative route have different substrates")
    ids = set()
    hatu = json.loads((ROOT/"experiment/evaluation/hatu-literature.json").read_bytes())
    hatu_records = []
    counts = dict.fromkeys(("rows","parseable_pairs","exact_acid","exact_amine","exact_pair"), 0)
    with ZipFile(io.BytesIO(inner)) as source:
        for name in source.namelist():
            if not name.endswith(".csv") or name.startswith("__MACOSX/"):
                continue
            with io.TextIOWrapper(source.open(name), encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    a, b = (canonical_parent(row[col]) for col in ("COOH SMILES","Amine SMILES"))
                    ids.add(row["Reaction ID"])
                    if row[hatu["field"]].strip().upper() == hatu["exact_name"]:
                        hatu_records.append({"reaction_id":row["Reaction ID"], "smiles":row["Coupling Agent SMILES"]})
                    counts["rows"] += 1
                    counts["parseable_pairs"] += bool(a and b)
                    counts["exact_acid"] += a == acid
                    counts["exact_amine"] += b == amine
                    counts["exact_pair"] += (a, b) == (acid, amine)
    if counts != expected["counts"] or len(ids) != expected["unique_reaction_ids"]:
        raise ValueError(f"External substrate count mismatch: {counts}, {len(ids)} unique reaction IDs")
    if sorted(hatu_records, key=lambda r:r["reaction_id"]) != sorted(hatu["records"], key=lambda r:r["reaction_id"]):
        raise ValueError("External HATU name or structure records changed")
    model = Chem.MolFromSmiles(hatu["model_smiles"])
    if not (Chem.MolToInchiKey(model) == hatu["model_inchikey"] and
            model.HasSubstructMatch(Chem.MolFromSmarts("[C](=[N+])([N;X3])[O][#7]"))):
        raise ValueError("The model structure does not encode the expected O linkage")
    for record in hatu_records:
        mol = Chem.MolFromSmiles(record["smiles"])
        if not (Chem.MolToInchiKey(mol) == hatu["literature_inchikey"] and
                mol.HasSubstructMatch(Chem.MolFromSmarts("[C](=[N+])([N;X3])[#7;R]")) and
                mol.HasSubstructMatch(Chem.MolFromSmarts("[#7+]~[O-]"))):
            raise ValueError(f"Unexpected HATU connectivity in {record['reaction_id']}")
    print(json.dumps({"counts": counts, "unique_reaction_ids": len(ids),
                      "HATU_labelled_records": len(hatu_records)}, indent=2))


if __name__ == "__main__":
    main()
