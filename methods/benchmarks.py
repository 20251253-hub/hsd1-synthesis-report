"""Recheck yield models on their published test splits and record cohort overlap."""

import csv
import gzip
import pickle
import sys
from pathlib import Path

import numpy as np
from evaluate import HERE


def metrics(actual, pred):
    errors = pred - actual
    return dict(n_test=len(actual), mae_points=float(abs(errors).mean()),
                rmse_points=float(np.sqrt(np.mean(errors**2))),
                r2=float(1-np.sum(errors**2)/np.sum((actual-actual.mean())**2)))


def test_bert():
    import pandas as pd
    from rxn_yields.core import SmilesClassificationModel
    from rxn_yields.data import generate_buchwald_hartwig_rxns

    for directory in sorted(Path("trained_models/buchwald_hartwig").iterdir()):
        if not directory.is_dir():
            continue
        sheet, split = directory.name.split("_split_")
        start = int(split)-1
        data = pd.read_excel("data/Buchwald-Hartwig/Dreher_and_Doyle_input_data.xlsx",
                             sheet_name=sheet, engine="openpyxl")
        train = data.iloc[:start]["Output"]
        test = data.iloc[start:].copy()
        smiles = list(generate_buchwald_hartwig_rxns(test))
        ckpt = next(directory.glob("checkpoint-*/pytorch_model.bin")).parent
        model = SmilesClassificationModel("bert",str(ckpt),num_labels=1,use_cuda=False,
                    args={"regression":True,"silent":True,"use_multiprocessing":False,"process_count":1,
                          "n_gpu":0,"no_cache":True,"wandb_project":None})
        raw, _ = model.predict(smiles)
        pred = np.asarray(raw).reshape(-1)*train.std()+train.mean()
        yield dict(split=sheet,checkpoint=str(ckpt),training_rows=start,**metrics(test["Output"].to_numpy(),pred))


def test_drfp():
    from sklearn.ensemble import RandomForestRegressor
    with gzip.open("data/az/az-2048-3-true.pkl.gz","rb") as f:
        splits = pickle.load(f)
    for i,s in enumerate(splits):
        x = np.concatenate([s[k]["X"] for k in ("train","valid")])
        y = np.concatenate([s[k]["y"] for k in ("train","valid")])
        train_pairs = list(zip(np.concatenate([s[k]["smiles"] for k in ("train","valid")]), y))
        unique_indices = sorted({pair:j for j,pair in enumerate(train_pairs)}.values())
        test_pairs = set(zip(s["test"]["smiles"],s["test"]["y"]))
        for label, rows in [("repository",np.arange(len(x))),("unique_input_and_label",unique_indices)]:
            model = RandomForestRegressor(n_estimators=1000,random_state=42,n_jobs=2).fit(x[rows],y[rows])
            pred = model.predict(s["test"]["X"])
            yield dict(split=i+1,training_variant=label,training_rows=len(rows),
                       train_test_exact_pair_overlap=len(set(train_pairs)&test_pairs),
                       **metrics(s["test"]["y"],pred))


if __name__ == "__main__":
    mode = sys.argv[1]
    output = HERE / ("benchmark_"+mode+".csv")
    rows = []
    for result in {"drfp":test_drfp,"bert":test_bert}[mode]():
        rows.append(result)
        tmp = output.with_suffix(".tmp")
        with tmp.open("w",newline="",encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream,fieldnames=result)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(output)
        print(result,flush=True)
