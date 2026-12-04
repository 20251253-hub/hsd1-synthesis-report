"""Plot held-out error distributions and the paired condition-input comparison."""
import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parent


def rows(name):
    with (ROOT/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def main():
    bert=[float(r["mae_points"]) for r in rows("benchmark_bert.csv") if r["split"].startswith("FullCV")]
    drfp=[float(r["mae_points"]) for r in rows("benchmark_drfp.csv") if r["training_variant"]=="repository"]
    assert len(bert)==len(drfp)==10
    fig,axes=plt.subplots(1,2,figsize=(10.8,4.7),layout="constrained")
    for key,axis,values,color,title in zip(("bert","drfp"),axes,(bert,drfp),("#245a83","#8d4935"),
                                           ("Yield-BERT · Buchwald–Hartwig","DRFP–RF · AstraZeneca ELN")):
        result=json.loads((ROOT/("input_sensitivity_"+key+".json")).read_bytes())
        axis.scatter([1+(i-4.5)*.036 for i in range(10)],values,s=30,alpha=.78,c=color,label="Published splits")
        axis.bar([2,3],[result["complete_inputs"]["mae_points"],result["reactants_only"]["mae_points"]],
                 width=.58,color=[color,"#b7bec4"])
        axis.set_xticks([1,2,3],["10 held-out\nsplits","Full\ninputs","Reactants\nonly"])
        axis.set_ylabel("Mean absolute error (percentage points)")
        axis.set_title(title)
        axis.set_ylim(0, max(25,max(values)*1.15))
        axis.grid(axis="y",alpha=.2)
        axis.set_axisbelow(True)
        axis.spines[["right","top"]].set_visible(False)
        axis.text(.99,.97,f'Paired input test: n = {result["paired_rows"]}',ha="right",va="top",
                  transform=axis.transAxes,fontsize=9)
    fig.savefig(ROOT/"validation_errors.png",dpi=180)
    plt.close(fig)


if __name__=="__main__":
    main()
