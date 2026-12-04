import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import Draw

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def canon(s):
    mol = Chem.MolFromSmiles(s)
    return Chem.MolToSmiles(mol) if mol else s


def summarize_conditions(folder):
    ask = read(folder / "askcos.json")
    groups = []
    for row in table(folder / "parrot.csv"):
        if row["top-k"] == "top-1":
            groups.append([])
        groups[-1].append(row)
    assert len(ask) == len(groups)
    result = []
    for step, group in zip(ask, groups):
        assert [canon(side) for side in step["smiles"].split(">>")] == [
            canon(side) for side in group[0]["rxn_smiles"].split(">>")]
        aa = {canon(a["smi_or_name"]) for p in step["proposals"][:3] for a in p["agents"]
              if a.get("role") != "REACTANT" and a.get("smi_or_name")}
        pp = {canon(r[col]) for r in group[:3] for col in ("catalyst1","solvent1","solvent2","reagent1","reagent2")
              if r[col]}
        result.append(dict(id=step["id"],step=step["step"],askcos_candidates=len(step["proposals"]),
                           parrot_candidates=len(group),common_top3_components=sorted(aa & pp)))
    (folder / "condition_agreement.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    return result


def refresh():
    candidates = read(ROOT/"inputs.json")["candidates"]
    fig = ROOT / "candidate_structures.png"
    if not fig.is_file():
        Draw.MolsToGridImage([Chem.MolFromSmiles(c["smiles"]) for c in candidates],molsPerRow=3,
                             legends=[c["id"] for c in candidates],subImgSize=(350,250)).save(fig)
    status = read(ROOT/"overnight_status.json")
    runs = defaultdict(list)
    for path in sorted((ROOT/"search_runs").glob("CHEMBL*.json")):
        run = read(path)
        runs[run["settings"]["id"]].append(run)
    folders = [f for f in ROOT.glob("evaluation*") if f.is_dir()
               and all((f/name).is_file() for name in ("askcos.json","parrot.csv","yieldbert.json","drfp.json"))]
    # Prefer coverage, then fewer total reaction steps. Never use a partial model evaluation.
    folder = min(folders, key=lambda f: (-len({r["id"] for r in read(f/"steps.json")}),
                                          len(read(f/"steps.json")), f.name))
    conditions = summarize_conditions(folder)
    selected = defaultdict(list)
    for row in read(folder/"steps.json"):
        selected[row["id"]].append(row)
    lines = ["# 11β-HSD1 후보의 합성 가능성 계산", "",
             f"집계 시각 {datetime.now().astimezone():%Y-%m-%d %H:%M %Z}. 야간 작업 상태는 `{status['phase']}`입니다.", "",
             "딥러닝 과제의 finalists.csv에 기록된 세 구조를 평가했습니다. 억제 활성과 IIH 치료 효과는 이 계산의 측정 항목에 포함되지 않습니다.", "",
             "![세 후보 구조](candidate_structures.png)", "",
             "| 후보 | 기본 탐색에서 반환한 완결 경로¹ | 야간 완결 탐색 / 종료 탐색² | 조건까지 평가한 대표 경로 |",
             "|---|---:|---:|---:|"]
    for c in candidates:
        cid = c["id"]
        base = read(ROOT/(cid+"-2026.json"))
        tries = runs[cid]
        successes = sum(any(r["solved"] for r in t["routes"]) for t in tries)
        n = len(selected[cid])
        lines.append(f"| {cid} | {len(base['solved_route_indices'])} | {successes} / {len(tries)} | {str(n)+'단계' if n else '평가할 완결 경로 없음'} |")
    lines.extend(["","¹ 기본 탐색은 USPTO·RingBreaker, ZINC, 시드 2026, 최대 200회입니다. 완결은 경로 말단이 공개 재고 파일에 모두 포함된다는 뜻입니다. 구매 가능 여부와 실험 성공 여부는 확인하지 않았습니다.",
                  "","² 한 번의 탐색에서 완결 경로를 하나 이상 반환하면 1회로 집계합니다. 이 비율은 선택한 설정에서의 탐색 결과입니다.","",
                  "## 대표 경로의 단계별 조건 비교","",
                  "| 후보 | 단계 | ASKCOS 후보 | Parrot 후보 | 각 모델 상위 3개에서 공통으로 나온 성분 (SMILES) |",
                  "|---|---:|---:|---:|---|"])
    for row in conditions:
        overlap = ", ".join("`"+v+"`" for v in row["common_top3_components"]) or "없음"
        lines.append(f"| {row['id']} | {row['step']} | {row['askcos_candidates']} | {row['parrot_candidates']} | {overlap} |")
    lines.extend(["","성분은 RDKit 표준 SMILES로 비교했습니다. 염 표기와 성분 역할의 차이가 남을 수 있습니다. 공통 성분은 추가 검토 단서이며 실험 조건의 검증 결과가 아닙니다.","",
                  "## 수율 모델 검산","","| 모델과 시험 분할 | 시험 반응 수 | 평균 절대 오차 (%p) | R² |","|---|---:|---:|---:|"])
    for name, label in [("yieldbert","Yield-BERT, Buchwald–Hartwig FullCV_01"),("drfp","DRFP + 랜덤 포레스트, AZ ELN 공개 분할 1")]:
        result = read(folder/(name+".json"))
        lines.append(f"| {label} | {result['test_count']} | {result['test_mae_points']:.2f} | {result['test_r2']:.3f} |")
    lines.extend(["","시험 데이터셋이 달라 두 점수로 모델의 우열을 판단할 수 없습니다. 후보 반응에는 조건이 확정되지 않아 계산한 원시 출력을 진단값으로 보관하고 보고 수율은 미정으로 두었습니다.","",
                  "## 결과 파일","",f"- [단계별 정방향 반응과 선택한 경로]({folder.name}/steps.json)",
                  f"- 조건 모델 원본 [ASKCOS]({folder.name}/askcos.json), [Parrot]({folder.name}/parrot.csv)",
                  f"- 수율 진단 원본 [Yield-BERT]({folder.name}/yieldbert.json), [DRFP]({folder.name}/drfp.json)",
                  "- [탐색 설정별 결과](search_comparison.csv)와 [진행 상태](overnight_status.json)",
                  "- SynthEx의 Gemini 기반 전략 생성은 이번 분석에서 실행하지 않았습니다."])
    local_completion=ROOT/"synthex_leaf_completion.json"
    if local_completion.exists():
        loc=read(local_completion)
        solved=sum(x["status"]=="solved" for x in loc["results"])
        lines.append(f"- [SynthEx 로컬 중간체 탐색]({local_completion.name})에서 현재 {len(loc['results'])}개 중 {solved}개의 완결 경로를 찾았습니다. 이 단계는 같은 AiZynthFinder 백엔드를 사용합니다.")
    for key, label in [("bert","Yield-BERT 체크포인트별"),("drfp","DRFP 분할별 및 중복 민감도")]:
        path = ROOT / f"benchmark_{key}.csv"
        if path.exists():
            lines.append(f"- [{label} 검산]({path.name}) ({len(table(path))}개 평가 완료)")
    audit = ROOT/"structure_audit.json"
    if audit.exists():
        lines.extend(["", "## 도킹 구조 및 재고 대조", "",
                      "| 후보 | 결합 연결이 일치한 포즈 | 중성화 후 전체 InChIKey가 일치한 포즈 |",
                      "|---|---:|---:|"])
        for row in read(audit)["docking_identity"]:
            key = row["input"]["neutral_parent_inchikey"]
            keys = [p["neutral_parent_inchikey"] for p in row["poses"]]
            lines.append(f"| {row['id']} | {sum(k[:14]==key[:14] for k in keys)} / {len(keys)} | {keys.count(key)} / {len(keys)} |")
        lines.extend(["","CHEMBL3471843의 입력에는 미지정 입체중심이 하나 있습니다. 도킹 구조에서 선택된 입체형은 합성 입력의 별도 가정입니다.",
                      "", "[도킹 구조 및 선택 경로의 말단 재고 검산](structure_audit.json)"])
        replay=ROOT/"template_replay.json"
        if replay.exists():
            attempted=[step for route in read(replay) for step in route["steps"]]
            matched=sum(s["precursors_reproduced"] for s in attempted)
            lines.append(f"초기 두 경로와 중간체 보완 경로의 반응 템플릿을 다시 적용한 결과, {len(attempted)}단계 중 {matched}단계에서 입체표기를 포함한 전구체 조합이 재현됐습니다. [단계별 검산](template_replay.json)")
        stereo = ROOT/"stereo_sensitivity/comparison.json"
        if stereo.exists():
            lines.append(f"[입체이성질체별 추가 탐색]({stereo.relative_to(ROOT).as_posix()}) ({len(read(stereo))}회 완료)")
        for p in sorted((ROOT/"stereo_sensitivity").glob("graft-*.json")):
            r=read(p)
            status_text=("완결 경로 "+str(len(r["forward_reactions"]))+"단계" if r.get("solved") else
                         "설정 범위에서 미완결" if r.get("complete") else "중간체 탐색 중")
            lines.append(f"- 도킹 포즈 {r['poses_matching']}개와 일치하는 입체형의 [독립 탐색]({p.relative_to(ROOT).as_posix()}) · {status_text}")
    lines.extend(["","## 탐색 재현성과 막힌 중간체","",
                  "동일 후보에 대해 여러 시드와 설정에서 반환된 정방향 반응 집합을 비교했습니다. 중간체 빈도는 미완결 탐색마다 최상위 경로 한 개만 사용합니다.","",
                  "| 후보 | 서로 다른 완결 반응 집합 | 가장 자주 재고에 없었던 말단 구조 | 해당 미완결 탐색 수 |","|---|---:|---|---:|"])
    for c in candidates:
        trials=runs[c["id"]]
        signatures={r["signature"] for t in trials for r in t["routes"] if r["solved"]}
        missing=Counter()
        for t in trials:
            if t["routes"] and not any(r["solved"] for r in t["routes"]):
                missing.update({m["smiles"] for m in t["routes"][0]["leaves"] if not m["in_stock"]})
        smi, count=missing.most_common(1)[0] if missing else ("—",0)
        lines.append(f"| {c['id']} | {len(signatures)} | `{smi}` | {count} |")
    robustness=[]
    for c in candidates:
        unique={r["signature"]:r for trial in runs[c["id"]] for r in trial["routes"] if r["solved"]}
        if not unique:
            continue
        chosen=min(unique.values(),key=lambda r:(len(r["forward_reactions"]),r["signature"]))
        for smi in sorted({x["smiles"] for x in chosen["leaves"]}):
            retained=[r for r in unique.values() if all(x["smiles"]!=smi for x in r["leaves"])]
            robustness.append({"id":c["id"],"reference_signature":chosen["signature"],"stock_leaf":smi,
                "distinct_solved_routes":len(unique),"routes_avoiding_leaf":len(retained),
                "min_steps_avoiding_leaf":min((len(r["forward_reactions"]) for r in retained),default=None)})
    if robustness:
        path=ROOT/"stock_sensitivity.json"
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(robustness,indent=2),encoding="utf8")
        tmp.replace(path)
        lines.extend(["","## 출발물질 한 종류가 없을 때의 대안","",
                      "야간 탐색에서 반환된 서로 다른 완결 경로를 비교했습니다. 후보별 최단 경로 하나를 택해 말단 구조를 하나씩 제외하고, 그 구조 없이도 남는 경로를 셌습니다. 이 표는 이미 찾은 경로에 대한 사후 분석입니다.","",
                      "| 후보 | 확인한 말단 수 | 대안 경로가 하나 이상 있는 말단 수 |","|---|---:|---:|"])
        for c in candidates:
            rows=[v for v in robustness if v["id"]==c["id"]]
            if rows:
                lines.append(f"| {c['id']} | {len(rows)} | {sum(v['routes_avoiding_leaf']>0 for v in rows)} |")
        lines.append("\n[말단별 대안 경로 수와 최소 단계](stock_sensitivity.json)")
    lines.extend(["","## 조건 성분을 생략했을 때의 민감도","",
                  "같은 시험 반응과 같은 모델에서 입력에 담은 성분만 바꾸었습니다. 아래 오차는 해당 시험 반응에서 측정했습니다.","",
                  "| 모델 | 짝지은 시험 반응 수 | 전체 입력 MAE (%p) | 반응물만 입력한 MAE (%p) |","|---|---:|---:|---:|"])
    for key, label in [("bert","Yield-BERT"),("drfp","DRFP + 랜덤 포레스트")]:
        p=ROOT/f"input_sensitivity_{key}.json"
        if p.exists():
            s=read(p)
            lines.append(f"| [{label}]({p.name}) | {s['paired_rows']} | {s['complete_inputs']['mae_points']:.2f} | {s['reactants_only']['mae_points']:.2f} |")
    sensitivity=ROOT/"input_sensitivity_drfp.json"
    if sensitivity.exists():
        s=read(sensitivity)
        lines.extend(["",f"DRFP 전체 입력을 현재 설치 버전으로 다시 계산하면 공개 파일의 지문과 {s['paired_rows']}개 중 {s['rebuilt_full_fingerprints_matching_stored']}개가 일치합니다. 위 민감도 비교는 두 입력 모두 현재 인코더로 계산했고, 분할별 성능 검산은 공개 파일에 저장된 지문을 사용했습니다."])
    coverage=ROOT/"evaluation/coverage.json"
    if coverage.exists():
        cover=read(coverage)
        q=cover["test_nearest_similarity_quantiles"]
        lines.extend(["","## 기본 경로와 AZ 학습 반응의 유사도","",
                      "모든 입력에서 조건을 제거하고 같은 DRFP 구현으로 다시 인코딩했습니다. 각 반응에 대해 가장 유사한 학습 반응 하나의 Tanimoto 계수를 구했습니다.",
                      "",f"AZ 시험 반응 {cover['test_rows']}건의 최근접 유사도 중앙값은 {q['p50']:.3f}, 5백분위수는 {q['p05']:.3f}입니다.","",
                      "| 후보 | 단계 | 학습 반응과의 최대 유사도 |","|---|---:|---:|"])
        for row in cover["steps"]:
            lines.append(f"| {row['id']} | {row['step']} | {row['max_training_similarity']:.3f} |")
        overlaps=[row["overlapping_test_rows"] for row in cover["split_overlap_checks"]]
        lines.extend(["",f"공개 AZ 분할에서 시험 입력 문자열이 학습 입력에도 존재하는 경우가 분할별 {min(overlaps)}~{max(overlaps)}행 있었습니다. "
                      "[이 행들을 제외한 재평가 및 평균 예측 기준선](evaluation/coverage.json)을 함께 보관했습니다."])
    if (ROOT/"model_manifest.json").exists():
        lines.append("\n[모델 버전, 입력 출처 및 파일 해시](model_manifest.json)")
    alt=ROOT/"alternative_routes"
    if (alt/"condition_agreement.json").exists():
        lines.extend(["","## 대체 경로와 추가 모델 검사","",
                      "첫 탐색에서 완결된 경로 중 마지막 반응이 대표 경로와 다른 최단 경로를 골랐습니다. 동률이면 모델의 반환 순서를 사용했습니다.",
                      "", "[대체 경로의 단계별 반응](alternative_routes/steps.json) · [ASKCOS와 Parrot의 공통 성분](alternative_routes/condition_agreement.json) · [ASKCOS 그래프 모델 출력](alternative_routes/askcos_graph.json)"])
    if (ROOT/"frontier/attempts.json").exists():
        items=read(ROOT/"frontier/attempts.json")
        lines.extend(["","## CHEMBL3471843 미완결 경로 보완","",
                      f"미완결 경로에 남은 재고 밖 중간체를 독립적인 탐색 대상으로 삼았습니다. 지금까지 중간체 {len(items)}종의 [추가 탐색 기록](frontier/attempts.json)이 저장됐습니다."])
        p=ROOT/"frontier/closed_tree.json"
        if p.exists():
            t=read(p)
            lines.append(f"원래 경로에 추가 경로를 연결해 {len(t['forward_reactions'])}단계 경로를 얻었습니다. 연결 지점의 InChIKey, 순환 여부, 말단의 ZINC 재고 포함 여부를 검산했습니다. [연결된 전체 경로](frontier/closed_tree.json)")
        extended=ROOT/"evaluation-frontier/coverage.json"
        if extended.exists():
            lines.append(f"[중간체 보완 후 전체 {len(read(extended)['steps'])}개 단계의 학습 데이터 유사도](evaluation-frontier/coverage.json)")
    if (ROOT/"validation_errors.png").exists():
        lines.extend(["","![수율 모델 시험 분할별 오차와 입력 조건 생략에 따른 변화](validation_errors.png)"])
    batches=sorted((ROOT/"branch_review").glob("batch-*/done.json"))
    if batches:
        lines.extend(["","## 밤사이 새로 평가한 반응","",
                      "각 시점에 발견된 완결 경로를 대상으로 이미 평가한 반응을 제외하고, 서로 다른 경로에 자주 등장한 단계부터 후보당 최대 두 개를 골랐습니다.","",
                      "| 회차 | 조건·수율 진단을 모두 마친 추가 반응 수 | 근거 |","|---:|---:|---|"])
        for p in batches:
            f=p.parent
            n=read(p)["verified_steps"]
            link=(f/"steps.json").relative_to(ROOT).as_posix()
            lines.append(f"| {f.name.split('-')[-1]} | {n} | [입력과 출처]({link}) |")
    target=ROOT/"결과요약.md"
    temp=target.with_suffix(".tmp")
    temp.write_text("\n".join(lines)+"\n",encoding="utf-8")
    temp.replace(target)


if __name__ == "__main__":
    refresh()
