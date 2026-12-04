"""On identical held-out rows compare supplied full inputs with reactant-only inputs."""
import csv
import gzip
import pickle
import sys
from pathlib import Path

import numpy as np
from benchmarks import metrics
from evaluate import HERE, write_json


def compare(truth, full, reduced):
    return {"complete_inputs":metrics(truth,full), "reactants_only":metrics(truth,reduced),
            "mean_absolute_prediction_change_points":float(np.mean(np.abs(reduced-full))),
            "paired_rows":len(truth)}


def bert():
    import pandas as pd
    from rxn_yields.core import SmilesClassificationModel
    from rxn_yields.data import canonicalize_with_dict, generate_buchwald_hartwig_rxns
    sheet = pd.read_excel("data/Buchwald-Hartwig/Dreher_and_Doyle_input_data.xlsx",sheet_name="FullCV_01",engine="openpyxl")
    sampled = sheet.iloc[2767:].sample(n=192,random_state=42)
    truth = sampled["Output"].to_numpy()
    full = generate_buchwald_hartwig_rxns(sampled)
    simple = [canonicalize_with_dict(halide)+".Cc1ccc(N)cc1>>"+s.split(">>")[1]
              for halide,s in zip(sampled["Aryl halide"],full)]
    checkpoint = next(Path("trained_models/buchwald_hartwig/FullCV_01_split_2768").glob("checkpoint*"))
    model = SmilesClassificationModel("bert",str(checkpoint),num_labels=1,use_cuda=False,
                 args={"regression":True,"silent":True,"n_gpu":0,"use_multiprocessing":False,
                       "process_count":1,"no_cache":True,"wandb_project":None})
    raw,_ = model.predict(list(full)+simple)
    train = sheet["Output"].iloc[:2767]
    preds = np.asarray(raw).reshape(-1)*train.std()+train.mean()
    return compare(truth,preds[:len(full)],preds[len(full):])


def drfp():
    from drfp import DrfpEncoder
    from sklearn.ensemble import RandomForestRegressor
    with gzip.open("data/az/az-2048-3-true.pkl.gz","rb") as f:
        s = pickle.load(f)[0]
    with open("data/az/az_no_rdkit.csv",encoding="utf-8-sig",newline="") as f:
        lookup = {}
        for r in csv.DictReader(f):
            full = ".".join(r[k] for k in ("reactant_smiles","solvent_smiles","base_smiles"))+">>"+r["product_smiles"]
            lookup[full] = r["reactant_smiles"]+">>"+r["product_smiles"]
    test = s["test"]
    reduced = [lookup[k] for k in test["smiles"]]
    x = np.concatenate([s[k]["X"] for k in ("train","valid")])
    y = np.concatenate([s[k]["y"] for k in ("train","valid")])
    model = RandomForestRegressor(n_estimators=1000,random_state=42,n_jobs=2).fit(x,y)
    opts=dict(n_folded_length=2048,radius=3,rings=True,include_hydrogens=True)
    rebuilt=np.asarray(DrfpEncoder.encode(test["smiles"],**opts))
    # Use the same encoder for both arms and quantify any library-version difference.
    result=compare(test["y"],model.predict(rebuilt),model.predict(np.asarray(DrfpEncoder.encode(reduced,**opts))))
    result["rebuilt_full_fingerprints_matching_stored"]=int(np.all(rebuilt==test["X"],axis=1).sum())
    return result


if __name__ == "__main__":
    mode=sys.argv[1]
    write_json(HERE/("input_sensitivity_"+mode+".json"),{"mode":mode,**{"bert":bert,"drfp":drfp}[mode]()})
