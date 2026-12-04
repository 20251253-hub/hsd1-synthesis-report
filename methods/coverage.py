"""Compare route steps to the AZ training reactions with identical input processing."""
import argparse
import csv
import gzip
import pickle

import numpy as np
from drfp import DrfpEncoder
from sklearn.ensemble import RandomForestRegressor

from benchmarks import metrics
from evaluate import HERE, write_json
import json


def encode(smiles):
    return np.asarray(DrfpEncoder.encode(list(smiles),n_folded_length=2048,radius=3,
                                         rings=True,include_hydrogens=True),dtype=np.int32)


def nearest(vectors, train):
    intersection = vectors @ train.T
    union = vectors.sum(axis=1)[:,None]+train.sum(axis=1)[None,:]-intersection
    similarity = intersection / np.maximum(1,union)
    return similarity.max(axis=1),similarity.argmax(axis=1)


def main(folder):
    with gzip.open("data/az/az-2048-3-true.pkl.gz","rb") as f:
        splits = pickle.load(f)
    with open("data/az/az_no_rdkit.csv",encoding="utf-8-sig",newline="") as f:
        lookup = {".".join(row[k] for k in ("reactant_smiles","solvent_smiles","base_smiles"))+">>"+row["product_smiles"]:
                  row["reactant_smiles"]+">>"+row["product_smiles"] for row in csv.DictReader(f)}
    results = []
    for i,s in enumerate(splits):
        x=np.concatenate([s[k]["X"] for k in ("train","valid")])
        y=np.concatenate([s[k]["y"] for k in ("train","valid")])
        train=set(np.concatenate([s[k]["smiles"] for k in ("train","valid")]))
        held=s["test"]
        mask=np.array([r not in train for r in held["smiles"]])
        model=RandomForestRegressor(n_estimators=1000,random_state=42,n_jobs=2).fit(x,y)
        pred=model.predict(held["X"])
        results.append({"split":i+1,"overlapping_test_rows":int((~mask).sum()),
                        "test_rows":len(mask),"no_identical_training_input":metrics(held["y"][mask],pred[mask]),
                        "constant_training_mean":metrics(held["y"][mask],np.full(mask.sum(),y.mean()))})
    s=splits[0]
    train=sorted({lookup[r] for k in ("train","valid") for r in s[k]["smiles"]})
    tv=encode(train)
    held=[lookup[r] for r in s["test"]["smiles"]]
    href,_=nearest(encode(held),tv)
    steps=json.loads((folder/"steps.json").read_bytes())
    scores,indices=nearest(encode([r["smiles"] for r in steps]),tv)
    output={"encoding":"reactants and product only; current DRFP implementation for every comparison",
            "distinct_train_reaction_inputs":len(train),"test_rows":len(held),
            "test_nearest_similarity_quantiles":dict(zip(["p05","p50","p95"],np.quantile(href,[.05,.50,.95]))),
            "steps":[dict(row,max_training_similarity=float(sc),closest_train_reaction=train[j],
                          empirical_test_fraction_at_or_below=float(np.mean(href<=sc)))
                     for row,sc,j in zip(steps,scores,indices)],"split_overlap_checks":results}
    write_json(folder/"coverage.json",output)


if __name__ == "__main__":
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default=HERE/"evaluation",type=Path)
    main(parser.parse_args().output)
