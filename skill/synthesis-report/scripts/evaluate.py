"""Evaluate selected reaction steps with the named repository's own environment."""

import argparse
import csv
import gzip
import json
import os
import pickle
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")
    tmp.replace(path)


def select_steps(folder):
    steps = []
    for candidate in json.loads((HERE / "inputs.json").read_bytes())["candidates"]:
        for path in sorted(HERE.glob(candidate["id"] + "-*.json")):
            result = json.loads(path.read_bytes())
            if not result["forward_reactions"]:
                continue
            steps.extend({"id": candidate["id"], "step": i, "smiles": reaction,
                          "route_file": path.name, "route_index": result["selected_index"]}
                         for i, reaction in enumerate(result["forward_reactions"], 1))
            break
    write_json(folder / "steps.json", steps)


def askcos(folder, steps, model="FP"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = "http://127.0.0.1:" + str(port)
    worker = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                               "--host", "127.0.0.1", "--port", str(port)])
    try:
        for _ in range(120):
            if worker.poll() is not None:
                raise RuntimeError("ASKCOS service exited")
            try:
                with urlopen(url + "/health", timeout=2) as response:
                    if json.load(response).get("message") == "Alive!":
                        break
            except OSError:
                time.sleep(1)
        else:
            raise TimeoutError("ASKCOS health check")
        results = []
        for step in steps:
            payload = json.dumps({"smiles": step["smiles"], "reagents": [], "n_conditions": 3}).encode()
            request = Request(url + "/api/v2/condition/"+model, data=payload,
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=180) as response:
                proposals = json.load(response)
            results.append(dict(step, proposals=proposals))
        write_json(folder / ("askcos.json" if model=="FP" else "askcos_graph.json"), results)
    finally:
        worker.terminate()
        worker.wait(timeout=30)


def parrot(folder, steps):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "input.txt"
        source.write_text("".join(row["smiles"] + "\n" for row in steps), encoding="ascii")
        output = Path(tmp) / "conditions.csv"
        subprocess.run([sys.executable, "inference.py", "--config_path", "configs/config_inference_use_uspto.yaml",
                        "--input_path", str(source), "--output_path", str(output),
                        "--num_workers", "1", "--inference_batch_size", "1", "--gpu", "-1"], check=True)
        rows = list(csv.DictReader(output.open(encoding="utf-8-sig")))
        if sum(r["top-k"] == "top-1" for r in rows) != len(steps):
            raise ValueError("Parrot row count mismatch")
        (folder / "parrot.csv").write_bytes(output.read_bytes())


def bert(folder, steps):
    import numpy as np
    import pandas as pd
    from rxn_yields.core import SmilesClassificationModel
    from rxn_yields.data import generate_buchwald_hartwig_rxns

    sheet = pd.read_excel("data/Buchwald-Hartwig/Dreher_and_Doyle_input_data.xlsx",
                          sheet_name="FullCV_01", engine="openpyxl")
    training = sheet.iloc[:2767]["Output"]
    held = sheet.iloc[2767:].copy()
    reference = list(generate_buchwald_hartwig_rxns(held))
    checkpoint = next(Path("trained_models/buchwald_hartwig/FullCV_01_split_2768").glob("checkpoint*"))
    model = SmilesClassificationModel("bert", str(checkpoint), num_labels=1, use_cuda=False,
                                      args={"regression": True, "use_multiprocessing": False,
                                            "process_count": 1, "n_gpu": 0, "silent": True,
                                            "no_cache": True, "wandb_project": None})
    def predict(smiles):
        raw, _ = model.predict(smiles)
        return np.atleast_1d(raw) * training.std() + training.mean()
    held_y = held["Output"].to_numpy()
    pred = predict(reference)
    y = predict([r["smiles"] for r in steps])
    write_json(folder / "yieldbert.json", {"checkpoint": str(checkpoint), "split": "FullCV_01",
               "train_count": len(training), "test_count": len(held), "test_mae_points": float(np.mean(abs(pred-held_y))),
               "test_r2": float(1-np.sum((pred-held_y)**2)/np.sum((held_y-held_y.mean())**2)),
               "steps": [dict(s, diagnostic_output_percent=float(v), reportable_yield_percent=None) for s,v in zip(steps,y)]})


def drfp(folder, steps):
    import numpy as np
    from drfp import DrfpEncoder
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import mean_absolute_error, r2_score

    with gzip.open("data/az/az-2048-3-true.pkl.gz", "rb") as f:
        split = pickle.load(f)[0]
    x = np.concatenate([split[k]["X"] for k in ("train", "valid")])
    y = np.concatenate([split[k]["y"] for k in ("train", "valid")])
    model = RandomForestRegressor(n_estimators=1000, random_state=42, n_jobs=3).fit(x, y)
    test = split["test"]
    pred = model.predict(test["X"])
    xs = DrfpEncoder.encode([r["smiles"] for r in steps], n_folded_length=2048, radius=3,
                            rings=True, include_hydrogens=True)
    result = model.predict(np.asarray(xs))
    write_json(folder / "drfp.json", {"split": 0, "train_count": len(x), "test_count": len(pred),
               "test_mae_points": float(mean_absolute_error(test["y"], pred)), "test_r2": float(r2_score(test["y"],pred)),
               "steps": [dict(s, diagnostic_output_percent=float(v), reportable_yield_percent=None) for s,v in zip(steps,result)]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["select", "askcos", "askcos_graph", "parrot", "bert", "drfp"])
    parser.add_argument("--output", type=Path, default=HERE / "evaluation")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    os.environ.setdefault("WANDB_MODE", "offline")
    if args.mode == "select":
        select_steps(args.output)
    else:
        steps = json.loads((args.output / "steps.json").read_bytes())
        if args.mode == "askcos_graph":
            askcos(args.output, steps, "GRAPH")
        else:
            {"askcos": askcos, "parrot": parrot, "bert": bert, "drfp": drfp}[args.mode](args.output, steps)
