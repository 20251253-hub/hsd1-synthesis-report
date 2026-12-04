"""Compose the verified tables, figures and optional Solar-authored Korean sections."""
import argparse
import json
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from prepare import ROOT, EXP, MAIN, main as prepare, read


def grid(doc, headings, records):
    t = doc.add_table(rows=0, cols=len(headings))
    t.style = "Light Shading Accent 1"
    for row in [headings, *records]:
        for cell, value in zip(t.add_row().cells, row):
            cell.text=str(value)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--solar-text",type=Path,help="Solar Pro 4 session's narrative JSON")
    parser.add_argument("--case",type=Path,help="Result directory produced by run_candidate.py")
    args=parser.parse_args()
    if not args.case:
        prepare()
        evidence=read(ROOT/"report/evidence.json")
    narrative=read(args.solar_text) if args.solar_text else {}
    sections=["선정 근거","합성 경로","반응 조건","수율과 한계"]
    if args.solar_text and (set(narrative)!=set(sections) or any(not isinstance(narrative[k],str) or not narrative[k].strip() for k in sections)):
        raise ValueError("Expected four non-empty Solar narrative sections")
    doc=Document()
    normal=doc.styles["Normal"]
    for style in [normal, doc.styles["Title"],doc.styles["Heading 1"],doc.styles["Heading 2"]]:
        style.font.name="Malgun Gothic"
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"맑은 고딕")
    normal.font.size=Pt(11)
    s=doc.sections[0]
    s.page_height,s.page_width=Cm(29.7),Cm(21)
    s.left_margin=s.right_margin=Cm(2.1)
    s.top_margin=s.bottom_margin=Cm(2)
    label="Solar Pro 4 보고서" if args.solar_text else "검산 자료집 · Solar 보고서 작성 전"
    s.header.paragraphs[0].text="AI 유기합성학   /   11β-HSD1"
    s.footer.paragraphs[0].text=label
    def heading(k):
        doc.add_heading(k,1)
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
    doc.add_heading("11β-HSD1 후보의 합성 경로와 반응 조건",0)
    doc.add_paragraph(label)
    heading(sections[0])
    doc.add_paragraph("중심 후보 CHEMBL4909099의 두 단계 경로를 비교 후보 두 개와 함께 분석했다. 완결 경로는 모든 말단 구조가 사용한 ZINC 재고 파일에 등재된 경우로 정의했다.")
    grid(doc,["후보","완결 탐색 / 종료 탐색","대표 경로"],
         [[r["id"],f"{r['solved_runs']} / {r['total_runs']}",f"{r['steps']}단계"] for r in evidence["candidates"]])
    doc.add_picture(str(EXP/"candidate_structures.png"),width=Cm(16.4))
    doc.add_paragraph("그림 1. 딥러닝 과제에서 선정한 후보 구조. 억제 활성과 치료 효과는 이 합성 계산에서 측정하지 않았다.")
    doc.add_page_break()
    heading(sections[1])
    doc.add_picture(str(ROOT/"report/figures/main_route.png"),width=Cm(16.4))
    doc.add_paragraph("그림 2. 각 줄은 전구체에서 생성물로 향하는 정방향 반응이다. 1단계는 아마이드 형성, 2단계는 Boc 보호기 제거에 해당한다.")
    doc.add_paragraph("기본 경로와 중간체 보완 경로의 템플릿 재적용 기록은 experiment/template_replay.json에 있다. CHEMBL3471843의 4단계 결과는 입체중심이 미지정된 입력을 기준으로 한다.")
    doc.add_page_break()
    heading(sections[2])
    overlap=[r for r in evidence["top3_overlap"] if r["id"]==MAIN]
    grid(doc,["단계","ASKCOS 후보 수","Parrot 후보 수","상위 3개 공통 성분 수"],
         [[r["step"],r["askcos_candidates"],r["parrot_candidates"],len(r["common_top3_components"])] for r in overlap])
    for r in overlap:
        doc.add_heading(f"{r['step']}단계 공통 성분",2)
        for component in r["common_top3_components"]:
            doc.add_paragraph(component)
    doc.add_paragraph("각 모델에서 상위 세 조합에 한 번이라도 등장한 성분들의 교집합이다. 성분 전체의 조합과 순위는 report/tables/conditions_top3.csv에 수록했다.")
    doc.add_page_break()
    heading(sections[3])
    grid(doc,["모델","시험 반응 수","MAE (%p)","R²"],
         [[k,v["test_count"],f"{v['test_mae_points']:.2f}",f"{v['test_r2']:.3f}"] for k,v in evidence["test_metrics"].items()])
    doc.add_picture(str(EXP/"validation_errors.png"),width=Cm(16.4))
    doc.add_paragraph("그림 3. 공개 시험 분할의 오차와 조건 성분 생략에 따른 오차 변화. 두 모델은 서로 다른 시험 데이터셋에서 평가했다.")
    doc.add_paragraph("대표 경로의 보고 수율은 모두 미확정이다. 모델 원시 출력과 보고 수율은 report/tables/yield_diagnostics.csv에 별도 열로 보존했다.")
    output=ROOT/"report"/("final.docx" if args.solar_text else "evidence-preview.docx")
    doc.save(output)
    print(output)


if __name__=="__main__":
    main()
