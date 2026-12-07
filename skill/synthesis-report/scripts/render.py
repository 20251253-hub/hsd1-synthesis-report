"""Compose the verified tables, figures and optional Solar-authored Korean sections."""
import argparse
import json
from pathlib import Path
from statistics import median

from docx import Document
from docx.oxml import OxmlElement
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from prepare import ROOT, EXP, MAIN, main as prepare, read, rows
from condition_labels import components, NAMES
from evidence_figures import main as draw_evidence_figures
from route_figure import main as draw_route
from fresh_report import SECTIONS


def grid(doc, headings, records, widths=None):
    t = doc.add_table(rows=0, cols=len(headings))
    t.style = "Light Shading Accent 1"
    if widths:
        t.autofit = False
        for column, width in zip(t.columns, widths):
            column.width = Cm(width)
    for row in [headings, *records]:
        table_row = t.add_row()
        for i,(cell, value) in enumerate(zip(table_row.cells, row)):
            cell.text=str(value)
            if widths:
                cell.width = Cm(widths[i])
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.line_spacing = Pt(13)
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.runs[0].font.size = Pt(10)
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--solar-text",type=Path,help="Solar Pro 4 session's narrative JSON")
    parser.add_argument("--case",type=Path,help="Result directory produced by run_candidate.py")
    args=parser.parse_args()
    if not args.case:
        prepare()
        if not args.solar_text:
            draw_route()
        draw_evidence_figures()
        evidence=read(ROOT/"report/evidence.json")
    narrative=read(args.solar_text) if args.solar_text else {}
    sections=["선정 근거","합성 경로","반응 조건","수율과 한계"]
    fields = sections if args.case else SECTIONS
    if args.solar_text and (set(narrative)!=set(fields) or any(not isinstance(narrative[k],str) or not narrative[k].strip() for k in fields)):
        raise ValueError("Incomplete Solar report fields")
    doc=Document()
    normal=doc.styles["Normal"]
    for style in [normal, doc.styles["Title"],doc.styles["Heading 1"],doc.styles["Heading 2"]]:
        style.font.name="Malgun Gothic"
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"맑은 고딕")
    normal.font.size=Pt(11)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = Pt(15)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    s=doc.sections[0]
    s.page_height,s.page_width=Cm(29.7),Cm(21)
    s.left_margin=s.right_margin=Cm(2.1)
    s.top_margin=s.bottom_margin=Cm(2)
    label="Solar Pro 4 보고서" if args.solar_text else "검산 자료집 · Solar 보고서 작성 전"
    s.header.paragraphs[0].text="AI 유기합성학   /   11β-HSD1"
    s.footer.paragraphs[0].text=label
    def heading(k, new_page=False):
        title = doc.add_heading(k,1)
        title.paragraph_format.page_break_before = new_page
        if narrative:
            for para in narrative[k].split("\n\n"):
                doc.add_paragraph(para.strip())
    if args.case:
        route=read(args.case/"routes.json")
        doc.add_heading(f"{route['id']} 합성 경로와 모델 결과",0)
        doc.add_paragraph(label)
        heading(sections[0])
        doc.add_paragraph(route["smiles"])
        if (args.case/"target.png").exists():
            doc.add_picture(str(args.case/"target.png"),width=Cm(10))
        heading(sections[1])
        if route["selected_index"] is None:
            doc.add_paragraph("설정한 탐색 예산에서 완결 경로가 반환되지 않았다. 단계별 조건과 수율 계산을 생략했다.")
        else:
            steps=read(args.case/"steps.json")
            for srow in steps:
                doc.add_paragraph(f"{srow['step']}단계   {srow['smiles']}")
            heading(sections[2])
            import csv
            with (args.case/"parrot.csv").open(encoding="utf-8-sig",newline="") as fp:
                parrot=[r for r in csv.DictReader(fp) if r["top-k"]=="top-1"]
            askcos=read(args.case/"askcos.json")
            assert len(steps)==len(askcos)==len(parrot)
            for a,r in zip(askcos,parrot):
                doc.add_paragraph(f"{a['step']}단계 ASKCOS 상위 후보   "+", ".join(x["smi_or_name"] for x in a["proposals"][0]["agents"] if x.get("role")!="REACTANT"))
                doc.add_paragraph("Parrot 상위 후보   "+", ".join(r[k] for k in ("catalyst1","solvent1","solvent2","reagent1","reagent2") if r[k]))
            heading(sections[3])
            bert,forest=[read(args.case/n)["steps"] for n in ("yieldbert.json","drfp.json")]
            grid(doc,["단계","Yield-BERT 진단값","DRFP 진단값","보고 수율"],
                 [[srow["step"],round(b["diagnostic_output_percent"],2),round(d["diagnostic_output_percent"],2),"미확정"] for srow,b,d in zip(steps,bert,forest)])
        output=args.case/("final.docx" if args.solar_text else "evidence-preview.docx")
        doc.save(output)
        print(output)
        return
    doc.add_heading("특발성 두개내압 항진증의 11β-HSD1 억제 후보 3종에 대한 합성 가능성 평가",0)
    doc.add_paragraph(label + (" · 본문·고찰·기전 해석은 Solar 작성, 수치표·그림은 원자료에서 생성" if narrative else ""))
    heading(sections[0])
    doc.add_paragraph("표 1. 랜덤 포레스트의 예측 활성(pIC50), GNINA 도킹 점수 및 경로 탐색 결과. 완결 횟수는 모든 말단 구조가 ZINC 재고에 포함된 경로를 하나 이상 찾은 탐색의 수다.")
    selection = {r["id"]:r for r in rows(EXP/"finalists.csv")}
    grid(doc,["후보","예측 pIC50","도킹 점수","완결 / 전체","대표 경로"],
         [[r["id"],f'{float(selection[r["id"]]["pred_pIC50"]):.2f}',f'{float(selection[r["id"]]["affinity"]):.2f}',
           f"{r['solved_runs']} / {r['total_runs']}",f"{r['steps']}단계"] for r in evidence["candidates"]])
    doc.add_picture(str(ROOT/"report/figures/candidate_structures.png"),width=Cm(16.4))
    doc.add_paragraph("그림 1. 딥러닝 과제에서 선정한 후보 구조. 억제 활성과 치료 효과는 이 합성 계산에서 측정하지 않았다.")
    heading(sections[1], new_page=True)
    doc.add_picture(str(ROOT/"report/figures/main_route.png"),width=Cm(15.5))
    doc.add_paragraph("그림 2. 각 줄은 전구체에서 생성물로 향하는 정방향 반응이다. 주황색은 아마이드 결합 형성 부위, 청록색은 Boc 보호기가 제거되는 부위를 표시한다.")
    formula_file = ROOT/"report/structure_check.json"
    if formula_file.is_file():
        doc.add_heading("중성 구조의 분자식 대조",2)
        for check in read(formula_file):
            precursors = " + ".join(check["reactant_formulas"])
            delta = check["reactants_minus_product"]
            order = [a for a in ("C","H","O") if a in delta]
            difference = "".join(a+(str(delta[a]) if delta[a]!=1 else "") for a in order)
            doc.add_paragraph(f'{check["step"]}단계   {precursors} → {check["product_formula"]}   (원소 조성 차이 {difference})')
        doc.add_paragraph("분자식 차이는 구조에 기록된 원자 수에서 계산했다. 부산물의 정체, 반응의 진행 또는 수율을 실험적으로 확인한 값은 아니다.")
    comparison = next(c for c in evidence["candidates"] if c["id"]=="CHEMBL3471843")
    incomplete = comparison["total_runs"]-comparison["solved_runs"]
    comparison_input = next(r["input"] for r in read(EXP/"structure_audit.json")["docking_identity"] if r["id"]=="CHEMBL3471843")
    unspecified = sum(label=="?" for _,label in comparison_input["stereocenters"])
    doc.add_paragraph(f"CHEMBL3471843 탐색 입력 · 입체중심 {unspecified}곳 미지정. 전체 탐색 {comparison['total_runs']}회, 예산 내 미완결 {incomplete}회.")
    center_search = evidence["archived_route_counts"][MAIN]
    doc.add_paragraph(narrative["경로 집계"] if narrative else f"중심 후보 탐색에서 반환한 경로 기록은 총 {center_search['returned']:,}건이다. "
                      f"완결 경로의 반응 문자열 모음을 비교해 중복을 합치면 {center_search['distinct_solved_reaction_sets']}종이다. "
                      "같은 경로를 여러 번 찾을 수 있어 이 수는 표 1의 완결 탐색 횟수와 다르다.")
    heading(sections[2], new_page=True)
    overlap=[r for r in evidence["top3_overlap"] if r["id"]==MAIN]
    doc.add_paragraph("표 2. 중심 후보의 모델별 1순위 조합. 온도는 ASKCOS의 제안값이며, Parrot은 현재 설정에서 온도를 출력하지 않는다.")
    top = []
    for row in rows(ROOT/"report/tables/conditions_top3.csv"):
        if row["id"] != MAIN or row["rank"] != "1":
            continue
        temperature = f'{float(row["temperature_K"]):.2f} K' if row["temperature_K"] else "미출력"
        top.append([row["step"], row["model"], " · ".join(components(row)), temperature])
    grid(doc, ["단계", "모델", "용매와 시약", "온도"], top)
    doc.add_paragraph("표 3. 모델별 전체 반환 조합 수와 상위 조합의 공통 성분. 공통 성분은 각 모델의 1~3순위에서 집계했다.")
    grid(doc, ["단계","ASKCOS 전체 반환 조합 수","Parrot 전체 반환 조합 수","공통 성분"],
         [[r["step"],r["askcos_candidates"],r["parrot_candidates"],
           " · ".join(NAMES.get(v,v) for v in r["common_top3_components"])] for r in overlap])
    batch = evidence["parrot_batch_comparison"]
    doc.add_heading("Parrot 입력 묶음과 조건 순위",2)
    doc.add_paragraph(narrative["조건 재현"] if narrative else f"대표 경로 밖의 대안 반응 {batch['alternative_reactions']}개를 원래의 {batch['groups']}개 묶음으로 다시 계산하자 "
                      f"조건 {batch['all_rows']}개의 순위와 점수가 모두 재현됐다. 반응 순서를 유지하고 한 묶음으로 입력하자 "
                      f"{batch['alternative_reactions'] - batch['top1_matched']}개 반응에서 1순위 조합이 달라졌다. "
                      f"상위 3개 조합을 같은 순위끼리 비교하면 {batch['top3_rows']}건 중 {batch['top3_matched']}건이 일치했다.")
    heading(sections[3], new_page=True)
    doc.add_paragraph("표 4. 중심 후보의 단계별 모델 출력과 실험 분리 수율. 모델 출력은 수율 % 척도로 표시한 진단값이다.")
    grid(doc,["단계","Yield-BERT 모델 출력 (%)","DRFP-RF 모델 출력 (%)","실험 분리 수율"],
         [[r["step"],f'{r["yieldbert_diagnostic"]:.2f}',f'{r["drfp_diagnostic"]:.2f}',r["reportable_yield"]]
          for r in evidence["yield_diagnostics"] if r["id"]==MAIN])
    doc.add_paragraph("표 5. 모델별 공개 시험 분할에서 측정한 평균 절대 오차(MAE)와 결정계수.")
    grid(doc,["모델","시험 반응 수","MAE (%p)","R²"],
         [[k,v["test_count"],f"{v['test_mae_points']:.2f}",f"{v['test_r2']:.3f}"] for k,v in evidence["test_metrics"].items()])
    doc.add_picture(str(ROOT/"report/figures/validation_errors.png"),width=Cm(16.4))
    doc.add_paragraph("그림 3. 조건 성분을 생략해도 반응물과 생성물은 입력에 남는다. 두 모델의 시험 자료는 서로 다르다. DRFP 전체 입력은 그림에서 지문을 재계산했고 표 5에서는 보관 지문을 써서 MAE가 각각 20.79와 20.80%p다.")
    split_checks = read(EXP/"evaluation/coverage.json")["split_overlap_checks"]
    if {s["split"] for s in split_checks} != set(range(1, 11)) or len(split_checks) != 10:
        raise ValueError("Expected one overlap-excluded benchmark for each of ten AZ splits")
    errors, baseline = [], []
    for split in split_checks:
        model, average = split["no_identical_training_input"], split["constant_training_mean"]
        if not (model["n_test"] == average["n_test"] == split["test_rows"] - split["overlapping_test_rows"]):
            raise ValueError("DRFP and mean baseline must use the same retained test rows")
        errors.append(model["mae_points"])
        baseline.append(average["mae_points"])
    wins = sum(m < b for m, b in zip(errors,baseline))
    doc.add_paragraph(narrative["수율 기준선"] if narrative else f"학습 입력과 같은 시험 행을 제외한 AZ 분할 10개에서 MAE 중앙값은 DRFP-RF {median(errors):.2f}%p, 학습 수율 평균을 항상 예측하는 기준선 {median(baseline):.2f}%p였다. 같은 시험 행에서 비교하면 {wins}개 분할에서 모델 오차가 더 작았다.")
    if narrative:
        doc.add_heading("출발물질 조달과 생성물 확인", 1).paragraph_format.page_break_before = True
        intermediate, target = read(formula_file)
        stock = evidence["main_stock_alternatives"]
        total = center_search["distinct_solved_reaction_sets"]
        doc.add_heading("어느 출발물질을 먼저 확인할까?", 2)
        doc.add_paragraph(f"중심 후보에서 얻은 서로 다른 완결 경로 {total}종을 대상으로, 그림 2의 두 출발물질을 하나씩 구할 수 없다고 가정했다. 각 물질이 말단에 없는 경로를 원래의 탐색 결과에서 다시 셌다.")
        stock_rows = []
        for label, key in (("퀴놀린 고리를 포함한 카복실산", "acid_smiles"), ("Boc 보호 스피로 아민", "protected_amine_smiles")):
            item = stock[intermediate[key]]
            shortest = item["shortest"]
            stock_rows.append([label, f"{item['avoiding']} / {total}", f"{shortest}단계" if shortest else "해당 경로 없음"])
        doc.add_paragraph("표 6. 각 출발물질을 말단에서 제외해도 남는 경로.")
        grid(doc, ["제외한 출발물질", "남은 경로 / 전체", "남은 최단 경로"], stock_rows)
        doc.add_paragraph(narrative["출발물질 조달"])
        doc.add_heading("두 단계의 생성물을 어떻게 구별할까?", 2)
        doc.add_paragraph("표 7. 중성 구조의 단일동위원소 질량과 양성자 하나가 붙은 1가 이온의 이론 m/z. 두 값 모두 구조에서 계산했다.")
        grid(doc, ["단계별 생성물", "중성 분자식", "중성 질량 (Da)", "[M+H]⁺ m/z"],
             [[label, row["product_formula"], f'{row["neutral_exact_mass"]:.4f}', f'{row["protonated_mz"]:.4f}']
              for label, row in (("1단계 보호 중간체", intermediate), ("2단계 목표 아민", target))])
        doc.add_paragraph(narrative["생성물 확인"])
        hatu = read(EXP/"evaluation/hatu-literature.json")
        first = next(r for r in rows(ROOT/"report/tables/conditions_top3.csv")
                     if r["id"] == MAIN and r["step"] == "1" and r["model"] == "ASKCOS FP" and r["rank"] == "1")
        if hatu["model_smiles"] not in first["components"].split(" | "):
            raise ValueError("The literature comparison uses a different coupling reagent")
        doc.add_heading("HATU라는 이름으로 연결되는 두 구조", 2)
        doc.add_paragraph(narrative["HATU 구조"])
        doc.add_heading("두 단계의 전자 이동과 시약 역할",1).paragraph_format.page_break_before = True
        doc.add_paragraph("표 8. 그림 2의 순결합 변화와 모델이 제안한 조건에 문헌 기전을 적용한 해석. 이 후보에서 중간체와 양성자 이동 순서를 측정한 자료는 없다.")
        grid(doc, ["항목","1단계 · 아마이드 형성","2단계 · Boc 제거"],
             [[name,narrative[f"1단계 {name}"],narrative[f"2단계 {name}"]]
              for name in ("전자 이동","형식전하","성분 역할")], widths=(2.2,7.3,7.3))
        doc.add_paragraph("문헌 근거 · Chan & Cox (2007), EDC/HOBt 반응 속도론. DOI 10.1021/jo701558y. Ashworth 등, Boc 산 분해 속도론. DOI 10.1021/jo101767h. Lundt 등, TFA 조건에서 tert-부틸기 반응. DOI 10.1111/j.1399-3011.1978.tb02896.x.")
        doc.add_paragraph("HATU 활성화 · Carpino 등 (2002). The Uronium/Guanidinium Peptide Coupling Reagents: Finally the True Uronium Salts. Angewandte Chemie International Edition 41, 441–445.")
        doc.add_heading("분석 방법과 출처", 1).paragraph_format.page_break_before = True
        doc.add_paragraph("표 9. 각 도구가 이 분석에서 실제로 수행한 계산.")
        grid(doc, ["도구", "입력", "이 보고서에서 사용한 결과"], [
            ["AiZynthFinder", "후보의 SMILES", "USPTO·RingBreaker 탐색 및 ZINC 말단 재고 대조"],
            ["SynthEx", "재고 밖 중간체", "로컬 중간체 탐색. AiZynthFinder 백엔드 사용"],
            ["ASKCOS FP", "단계별 정방향 반응", "시약·용매 조합과 온도 예측"],
            ["Parrot", "단계별 정방향 반응", "시약·용매 조합의 순위"],
            ["Yield-BERT", "반응 문자열", "공개 체크포인트의 수율 진단값과 시험 오차"],
            ["DRFP + 랜덤 포레스트", "반응 지문", "AZ ELN 분할의 수율 진단값과 훈련 반응 유사도"],
        ])
        doc.add_heading("문헌과 재현 자료", 2)
        doc.add_paragraph("Markey K 외. 11β-Hydroxysteroid dehydrogenase type 1 inhibition in idiopathic intracranial hypertension: a double-blind randomized controlled trial. Brain Communications (2020). https://doi.org/10.1093/braincomms/fcz050")
        doc.add_paragraph("Evaluation of Machine Learning Models for Condition Optimization in Diverse Amide Coupling Reactions. ACS Omega (2026). https://doi.org/10.1021/acsomega.6c01866")
        doc.add_paragraph("아마이드 반응 대조에는 저자가 공개한 Cleaned Data.zip의 산·아민 구조를 사용했다. https://doi.org/10.5281/zenodo.17337589")
        doc.add_paragraph("Abdelmoty I 외. Structural studies of reagents for peptide bond formation: Crystal and molecular structures of HBTU and HATU (1994). https://doi.org/10.1007/BF00126274")
        doc.add_paragraph("표 7은 RDKit의 CalcExactMolWt와 2022 CODATA 양성자 질량을 사용했다. https://physics.nist.gov/cgi-bin/cuu/Value?arp")
        doc.add_paragraph("프로젝트 저장소: https://github.com/20251253-hub/hsd1-synthesis-report")
        doc.add_paragraph("후보 선정은 experiment/finalists.csv, 도구별 소스·버전은 experiment/model_manifest.json, 경로와 재고 대조는 experiment/결과요약.md에 연결돼 있다. 새 실행의 작성 모델과 입력 해시는 solar-run.md에 기록한다.")
    output=ROOT/"report"/("final.docx" if args.solar_text else "evidence-preview.docx")
    doc.save(output)
    print(output)


if __name__=="__main__":
    main()
