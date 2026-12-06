"""Summarize per-split results without treating repeated holds as independent studies."""
import argparse
import csv
import html
import io
import json
import os
from datetime import datetime
from pathlib import Path
from statistics import median


DESIGNS = {
    "row":"행 무작위", "pair":"산·아민 조합 미관측", "acid":"산 미관측", "amine":"아민 미관측",
    "both":"두 기질 모두 미관측", "both_matched":"두 기질 대조군", "both_scaffold":"두 골격 모두 미관측",
    "scaffold_matched":"두 골격 대조군"}
MINIMUMS = {"pair":("pair",), "acid":("acid",), "amine":("amine",), "both":("acid","amine"),
            "both_scaffold":("acid_scaffold","amine_scaffold")}


def save(path, text):
    tmp=path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text,encoding="utf-8",newline="\n")
    os.replace(tmp,path)


def read(path):
    return json.loads(path.read_bytes())


def collect(root,plan):
    records=[]
    pairs=[]
    for phase in plan["phases"]:
        name=phase["name"]
        found={}
        for path in sorted((root/name).glob("r*-t*-*.json")):
            v=read(path)
            seed,design=v["seed"],v["design"]
            if not (phase["start_seed"]<=seed<phase["start_seed"]+phase["seeds"] and design in DESIGNS and
                    v["radius"]==phase["radius"] and v["trees"]==plan["trees"] and
                    v.get("row_policy","all")==phase["policy"] and v["archive_sha256"]==plan["archive_sha256"]):
                raise ValueError(f"Unexpected experiment in {path.name}")
            if any(v["overlap"][key] for key in MINIMUMS.get(design,())):
                raise ValueError(f"Leakage detected in {path.name}")
            if (seed,design) in found: raise ValueError(f"Duplicate split in {path.name}")
            found[seed,design]=v
            records.append(dict(phase=name,seed=seed,design=design,n_train=v["n_train"],n_test=v["n_test"],
                    baseline_mae=v["training_median"]["mae"],substrate_mae=v["substrates"]["mae"],
                    condition_mae=v["with_conditions"]["mae"],condition_r2=v["with_conditions"]["r2"],
                    reagent_accuracy=v["reagent"]["accuracy"],majority_accuracy=v["reagent"]["majority_accuracy"],
                    reagent_macro_recall=v["reagent"]["macro_recall"]))
        for (seed,design), a in found.items():
            control={"both":"both_matched","both_scaffold":"scaffold_matched"}.get(design)
            if (seed,control) not in found: continue
            b=found[seed,control]
            if (a["n_train"],a["n_test"],a["test_ids_sha256"]) != (b["n_train"],b["n_test"],b["test_ids_sha256"]):
                raise ValueError(f"Unmatched control for {name}/{seed}/{design}")
            pairs.append(dict(phase=name,seed=seed,design=design,
                delta_mae=a["with_conditions"]["mae"]-b["with_conditions"]["mae"],
                delta_accuracy=a["reagent"]["accuracy"]-b["reagent"]["accuracy"]))
    return records,pairs


def report(root,plan,state,stamp=None):
    records,pairs=collect(root,plan)
    total=sum(p["seeds"]*len(DESIGNS) for p in plan["phases"])
    rows=[]; comparisons=[]
    for phase in plan["phases"]:
        name=phase["name"]
        for design,label in DESIGNS.items():
            subset=[r for r in records if (r["phase"],r["design"])==(name,design)]
            if not subset:continue
            stats={k:median(r[k] for r in subset) for k in ("n_train","n_test","baseline_mae","substrate_mae",
                "condition_mae","condition_r2","reagent_accuracy","majority_accuracy","reagent_macro_recall")}
            rows.append({"phase":phase["label"],"design":label,"seeds":len(subset),**stats})
        for design in ("both","both_scaffold"):
            matched=[r["delta_mae"] for r in pairs if (r["phase"],r["design"])==(name,design)]
            if matched:
                comparisons.append({"phase":phase["label"],"design":DESIGNS[design],"seeds":len(matched),
                    "median_delta":median(matched),"min_delta":min(matched),"max_delta":max(matched),
                    "higher_error":sum(delta>0 for delta in matched)})
    if not stamp and state == "최종 검증 완료":
        if len(records) != total:
            raise ValueError("Cannot finalize an incomplete campaign")
        # Date the result set by its last completed fit across independent audits.
        stamp = max(datetime.fromisoformat(read(path)["finished"])
                    for phase in plan["phases"]
                    for path in (root / phase["name"]).glob("r*-t*-*.json")).isoformat()
    stamp=stamp or datetime.now().astimezone().isoformat(timespec="seconds")
    summary={"updated_at":stamp,"completed":len(records),"planned":total,"state":state,
             "results":rows,"matched_controls":comparisons}
    save(root/"summary.json",json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    if records:
        output=io.StringIO()
        writer=csv.DictWriter(output,fieldnames=records[0].keys(),lineterminator="\n")
        writer.writeheader();writer.writerows(records)
        save(root/"split_metrics.csv",output.getvalue())
    def table(headers,body):
        head="".join(f"<th>{html.escape(str(v))}</th>" for v in headers)
        cells="".join("<tr>"+"".join(f"<td>{html.escape(str(v))}</td>" for v in row)+"</tr>" for row in body)
        return f"<table><thead><tr>{head}</tr></thead><tbody>{cells}</tbody></table>"
    phase_status=[]
    for p in plan["phases"]:
        n=sum(r["phase"]==p["name"] for r in records)
        phase_status.append([p["label"],f"{n} / {p['seeds']*len(DESIGNS)}",p["available"]])
    html_rows=[[r["phase"],r["design"],r["seeds"],f"{r['baseline_mae']:.2f}",f"{r['substrate_mae']:.2f}",
                f"{r['condition_mae']:.2f}",f"{100*r['reagent_accuracy']:.1f}%",f"{100*r['majority_accuracy']:.1f}%"] for r in rows]
    page=f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta http-equiv="refresh" content="60">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>아마이드 외삽 검증</title>
<style>body{{font:16px/1.6 'Malgun Gothic',sans-serif;color:#192b36;background:#faf9f5;max-width:1100px;margin:2em auto;padding:0 1.2em}}h1,h2{{color:#163b51}}table{{border-collapse:collapse;background:white;width:100%;font-size:.9em}}td,th{{padding:.45em .55em;border-bottom:1px solid #cbd5d8;text-align:left}}th{{background:#184358;color:white}}section{{overflow:auto}}progress{{width:100%}}a{{color:#075877}}</style>
<h1>처음 보는 산과 아민에서 수율 예측은 얼마나 달라지는가?</h1>
<p>{html.escape(state)} · 완료 {len(records)} / {total} · 갱신 {stamp}</p>
<progress max="{total}" value="{len(records)}"></progress>
<h2>실행 일정</h2>{table(["분석","완료 / 예정","시작 가능 시각 (한국시간)"],phase_status)}
<p>12월 7일 09시부터 결과 완전성과 GitHub 제출본 복원을 점검한다. 다음 갱신은 60초 후다.</p>
<h2>분할별 결과</h2><p>값은 완료된 시드의 중앙값이다. MAE 단위는 퍼센트포인트(%p)다. 시약 분류는 문헌에 기록된 축합제의 식별자를 예측한다. 실제 최적 시약은 측정하지 않았다.</p>
<section>{table(["분석","시험 자료","시드 수","중앙값 기준선 MAE","기질만 MAE","기록 조건 포함 MAE","시약 정확도","최빈 시약 기준선"],html_rows)}</section>
<h2>동일 시험 행·동일 학습 크기의 대조</h2><p>양수는 두 기질 또는 골격을 모두 가린 모델의 MAE가 대조군보다 컸음을 뜻한다. 최솟값과 최댓값은 반복 간 범위다.</p>
{table(["분석","분할","짝 수","MAE 차이 중앙값","반복 범위"],[[x["phase"],x["design"],x["seeds"],f'{x["median_delta"]:+.2f}',f'{x["min_delta"]:+.2f} ~ {x["max_delta"]:+.2f}'] for x in comparisons])}
<h2>해석 범위</h2><p>총 3,884개 기록의 산과 아민을 역할별로 표준화했다. 중심 후보와 같은 산이나 아민이 없어, 이 분석은 해당 후보의 수율을 제시하지 않는다. 두 기질 또는 골격을 가릴 때는 한쪽만 새로운 혼합 행을 제외한다. 고리가 없는 분자는 역할별로 하나의 골격 그룹으로 취급한다. 동일 기록 민감도에서는 기질, 조건 세 열, 시간, 온도, 보고 수율까지 같은 기록을 한 번만 사용한다. 반복 분할은 같은 자료를 공유한다.</p>
<p><a href="https://doi.org/10.5281/zenodo.17337589">저자 공개 자료</a> · <a href="split_metrics.csv">분할별 원수치</a> · <a href="summary.json">검산 요약</a></p></html>"""
    save(root/"진행현황.html",page)
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    args=parser.parse_args()
    print(report(args.root,read(args.root/"plan.json"),"수동 검산")["completed"])
