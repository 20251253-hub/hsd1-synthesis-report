"""Repeated, substrate-disjoint evaluation on the published ORD amide dataset."""
import argparse
import csv
import hashlib
import io
import json
import os
import platform
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import rdkit
import sklearn
from rdkit import Chem, RDLogger
from rdkit.Chem import rdFingerprintGenerator
from rdkit.Chem.Scaffolds import MurckoScaffold
from scipy.sparse import csr_matrix, hstack
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupShuffleSplit, ShuffleSplit
from sklearn.preprocessing import OneHotEncoder

from check_amide_substrates import canonical_parent


ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ("row", "pair", "acid", "amine", "both", "both_matched", "both_scaffold", "scaffold_matched")
VERSION = 1


def write_json(path, data):
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


@lru_cache(maxsize=None)
def scaffold(smiles):
    ring = MurckoScaffold.MurckoScaffoldSmiles(smiles=smiles, includeChirality=False)
    # Acyclic compounds have an empty Murcko scaffold. Keep the entire acyclic
    # class on one side rather than leaking homologous chains across the split.
    return ring or "<acyclic>"


def fingerprint_matrix(smiles, radius):
    generator = rdFingerprintGenerator.GetMorganGenerator(radius=radius, fpSize=1024, includeChirality=True)
    unique = {s: generator.GetFingerprintAsNumPy(Chem.MolFromSmiles(s)) for s in set(smiles)}
    return csr_matrix(np.stack([unique[s] for s in smiles]), dtype=np.float32)


class Amides:
    def __init__(self, archive, radius, row_policy="all"):
        expected = json.loads((ROOT/"experiment/evaluation/amide-literature-check.json").read_bytes())
        raw = archive.read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        if self.digest != expected["source_archive_sha256"]:
            raise ValueError("Unexpected release archive")
        with ZipFile(io.BytesIO(raw)) as outer:
            name, = [n for n in outer.namelist() if Path(n).name == expected["file"]]
            inner = outer.read(name)
        if hashlib.sha256(inner).hexdigest() != expected["cleaned_data_sha256"]:
            raise ValueError("Unexpected cleaned amide data")
        rows = []
        with ZipFile(io.BytesIO(inner)) as data:
            for name in sorted(data.namelist()):
                if name.endswith(".csv") and not name.startswith("__MACOSX/"):
                    with io.TextIOWrapper(data.open(name), encoding="utf-8-sig", newline="") as stream:
                        rows.extend(csv.DictReader(stream))
        rows.sort(key=lambda r:r["Reaction ID"])
        self.source_rows = len(rows)
        self.row_policy = row_policy
        if len(rows) != expected["unique_reaction_ids"] or len({r["Reaction ID"] for r in rows}) != len(rows):
            raise ValueError("Invalid reaction ID count")
        if row_policy == "unique_record":
            unique = {}
            for r in rows:
                # A data sensitivity check only. Matching these recorded fields
                # does not prove the reports originated in the same physical experiment.
                signature = (canonical_parent(r["COOH SMILES"]),canonical_parent(r["Amine SMILES"]),
                             *(condition(r[k]) for k in ("Coupling Agent SMILES","Solvent SMILES","Additive SMILES")),
                             r["Time"].strip(),r["Temperature"].strip(),float(r["Yield"]))
                unique.setdefault(signature,r)
            rows = list(unique.values())
        self.ids = np.array([r["Reaction ID"] for r in rows])
        self.acids, self.amines = (np.array([canonical_parent(r[k]) for r in rows])
                                   for k in ("COOH SMILES", "Amine SMILES"))
        if None in self.acids or None in self.amines:
            raise ValueError("Unparseable substrate")
        self.scaffolds = tuple(np.array([scaffold(s) for s in ss]) for ss in (self.acids,self.amines))
        self.pairs = np.array([f"{a}|{b}" for a,b in zip(self.acids,self.amines)])
        self.y = np.array([float(r["Yield"]) for r in rows])
        if not np.all(np.isfinite(self.y) & (self.y >= 0) & (self.y <= 100)):
            raise ValueError("Invalid percent yield")
        self.x = hstack([fingerprint_matrix(s, radius) for s in (self.acids,self.amines)], format="csr")
        # Predict the recorded reagent identity, not an experimentally optimal reagent.
        # Salts/mixtures stay as recorded for condition columns. The literal fallback
        # preserves malformed source entries without treating missing values as labels.
        self.reagents = np.array([condition(r["Coupling Agent SMILES"]) for r in rows])
        if "<missing>" in self.reagents:
            raise ValueError("Undocumented reagent outcome")
        self.conditions = np.array([[condition(r[k]) for k in
                ("Coupling Agent SMILES","Solvent SMILES","Additive SMILES")] for r in rows])
        self.target_present = [int(np.sum(ss == expected[k])) for ss,k in
                               ((self.acids,"target_acid"),(self.amines,"target_amine"))]


@lru_cache(maxsize=None)
def condition(text):
    if not text.strip():
        return "<missing>"
    mol = Chem.MolFromSmiles(text)
    return Chem.MolToSmiles(mol) if mol else "raw:" + text


def partition(data, design, seed):
    ids = np.arange(len(data.y))
    if design == "row":
        return next(ShuffleSplit(n_splits=1,test_size=.20,random_state=seed).split(ids))
    groups = {"pair":data.pairs,"acid":data.acids,"amine":data.amines}
    if design in groups:
        return next(GroupShuffleSplit(n_splits=1,test_size=.20,random_state=seed).split(ids,groups=groups[design]))
    columns = data.scaffolds if "scaffold" in design else (data.acids,data.amines)
    held = []
    for i,col in enumerate(columns):
        _, indices = next(GroupShuffleSplit(n_splits=1,test_size=.4,random_state=seed+7919*i).split(ids,groups=col))
        held.append(np.isin(ids,indices))
    train, test = ids[~held[0] & ~held[1]], ids[held[0] & held[1]]
    if design.endswith("matched"):
        # Same test rows and training size as the paired double-holdout, but
        # individual building blocks may now also appear on the training side.
        pool = np.setdiff1d(ids,test)
        train = np.sort(np.random.default_rng(seed+5557).choice(pool,len(train),replace=False))
    elif any(set(col[train]) & set(col[test]) for col in columns):
        raise ValueError("Substrate leakage in double holdout")
    return train, test


def metrics(y, prediction):
    return {"mae":float(mean_absolute_error(y,prediction)), "r2":float(r2_score(y,prediction))}


def evaluate(data, design, seed, radius, trees, jobs):
    train, test = partition(data, design, seed)
    if np.intersect1d(train,test).size or min(len(train),len(test)) < 10:
        raise ValueError("Invalid train/test split")
    result = {"version":VERSION,"archive_sha256":data.digest,"design":design,"seed":seed,"radius":radius,
              "row_policy":data.row_policy,
              "trees":trees,"n_train":len(train),"n_test":len(test),
              "test_ids_sha256":hashlib.sha256("\n".join(data.ids[test]).encode()).hexdigest(),
              "overlap":{}}
    for name,values in zip(("acid","amine","pair","acid_scaffold","amine_scaffold"),
                            (data.acids,data.amines,data.pairs,*data.scaffolds)):
        result["overlap"][name] = int(np.isin(values[test],np.unique(values[train])).sum())
    if design in ("pair","acid","amine") and result["overlap"][design]:
        raise ValueError("Group leakage")
    y, observed = data.y[train],data.y[test]
    result["training_mean"] = metrics(observed,np.full(len(test),y.mean()))
    result["training_median"] = metrics(observed,np.full(len(test),np.median(y)))
    encode = OneHotEncoder(handle_unknown="ignore",dtype=np.float32)
    encode.fit(data.conditions[train])
    for key,features in (("substrates",data.x),("with_conditions",hstack((data.x,encode.transform(data.conditions)),format="csr"))):
        model = ExtraTreesRegressor(n_estimators=trees,min_samples_leaf=2,max_features=.35,
                                    n_jobs=jobs,random_state=seed)
        model.fit(features[train],y)
        result[key] = metrics(observed,model.predict(features[test]))
    clf = ExtraTreesClassifier(n_estimators=trees,min_samples_leaf=2,max_features="sqrt",n_jobs=jobs,random_state=seed)
    clf.fit(data.x[train],data.reagents[train])
    pred = clf.predict(data.x[test])
    values,counts = np.unique(data.reagents[train],return_counts=True)
    true = data.reagents[test]
    result["reagent"] = {"accuracy":float(np.mean(pred==true)),
        "majority_accuracy":float(np.mean(true==values[counts.argmax()])),
        "macro_recall":float(np.mean([np.mean(pred[true==k]==k) for k in np.unique(true)])),
        "unseen_label_rows":int(np.sum(~np.isin(true,values)))}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--seeds",type=int,required=True,nargs="+")
    parser.add_argument("--radius",type=int,default=2)
    parser.add_argument("--trees",type=int,default=192)
    parser.add_argument("--jobs",type=int,default=6)
    parser.add_argument("--row-policy",choices=("all","unique_record"),default="all")
    parser.add_argument("--deadline",help="Stop before starting another split at this ISO timestamp")
    parser.add_argument("--designs",nargs="+",choices=DESIGNS,default=DESIGNS)
    args=parser.parse_args()
    RDLogger.DisableLog("rdApp.warning")
    RDLogger.DisableLog("rdApp.error")
    args.output.mkdir(parents=True,exist_ok=True)
    data=Amides(args.archive,args.radius,args.row_policy)
    write_json(args.output/f"inputs-r{args.radius}.json",{"archive_sha256":data.digest,"rows":len(data.y),
        "row_policy":data.row_policy,"source_rows":data.source_rows,
        "unique_acids":len(set(data.acids)),"unique_amines":len(set(data.amines)),"unique_pairs":len(set(data.pairs)),
        "reagent_labels":len(set(data.reagents)),"exact_target_acid_and_amine_counts":data.target_present,
        "python":platform.python_version(),"rdkit":rdkit.__version__,"sklearn":sklearn.__version__})
    for seed in args.seeds:
        for design in args.designs:
            if args.deadline and datetime.now().astimezone()>=datetime.fromisoformat(args.deadline):
                return
            path=args.output/f"r{args.radius}-t{args.trees}-{seed}-{design}.json"
            if path.exists():
                old=json.loads(path.read_bytes())
                if (old["version"],old["archive_sha256"],old["design"],old["seed"],old["radius"],old["trees"],old.get("row_policy","all")) != (
                        VERSION,data.digest,design,seed,args.radius,args.trees,args.row_policy):
                    raise ValueError(f"Incompatible checkpoint: {path.name}")
                continue
            result=evaluate(data,design,seed,args.radius,args.trees,args.jobs)
            result["finished"]=datetime.now().astimezone().isoformat(timespec="seconds")
            write_json(path,result)
            print(path.name,result["n_test"],round(result["substrates"]["mae"],2),flush=True)


if __name__=="__main__":
    main()
