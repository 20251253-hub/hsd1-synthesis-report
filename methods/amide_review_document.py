"""Build the supplementary DOCX and PDF from a verified snapshot."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"skill/synthesis-report/scripts"))
from export_portable_pdf import export
from fresh_report import normalize_office_package


def grid(doc,headers,items):
    table=doc.add_table(rows=0,cols=len(headers))
    table.style="Light Shading Accent 1"
    for row in (headers,*items):
        for cell,val in zip(table.add_row().cells,row):
            cell.text=str(val)


def main(root):
    summary=json.loads((root/"summary.json").read_bytes())
    rows=summary["results"]
    phases=list(dict.fromkeys(r["phase"] for r in rows))
    if not phases:raise ValueError("No completed split results")
    complete=summary["completed"]==summary["planned"]
    doc=Document()
    norm=doc.styles["Normal"]
    norm.font.name="Malgun Gothic"
    norm.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"맑은 고딕")
    norm.font.size=Pt(10)
    section=doc.sections[0];section.page_height=Cm(29.7);section.page_width=Cm(21)
    doc.add_heading("아마이드 결합 반응의 기질 외삽 검증",0)
    doc.add_paragraph(f"11β-HSD1 후보 합성 보고서의 후속 분석 · {'최종 집계' if complete else '중간 집계'} · {summary['updated_at'][:16].replace('T',' ')} 한국시간")
    doc.add_heading("연구 질문과 자료",1)
    doc.add_paragraph("공개 아마이드 반응에서 처음 보는 카복실산과 아민이 함께 들어오면 수율 예측 오차가 얼마나 커지는지 시험했다. 원자료는 서로 다른 식별자를 가진 3,884건이다. 중심 후보 CHEMBL4909099의 산과 아민은 각각 정확히 일치하는 기록이 0건이다.")
    doc.add_paragraph("기질은 염과 전하를 정리한 입체화학 포함 구조 지문으로 표현했다. 수율 회귀는 같은 Extra Trees 설정에서 기질만 쓴 모델과 기록된 축합제·용매·첨가제까지 쓴 모델을 비교했다. 범주 인코더는 학습 자료에만 맞췄다. 별도의 분류기는 기질만으로 기록된 축합제 구조 식별자를 예측했다. 기록 빈도와 성능으로 최적 조건의 우열을 결정할 수는 없다.")
    doc.add_paragraph("각 분할의 학습 수율 중앙값과 학습 자료의 최빈 시약을 기준선으로 삼았다. 두 기질 또는 두 골격을 동시에 가린 분할의 대조군은 시험 행과 학습 크기를 똑같이 맞췄다. 같은 원자료에서 다시 나눈 시드 간 차이는 독립 실험의 신뢰구간으로 해석할 수 없다.")
    first = {row["design"]: row for row in rows if row["phase"] == phases[0]}
    if "행 무작위" in first and "두 기질 모두 미관측" in first:
        random = first["행 무작위"]
        unseen = first["두 기질 모두 미관측"]
        doc.add_heading("중심 후보에 적용하기 전에", 2)
        doc.add_paragraph(f'기질만 쓴 모델의 MAE는 {phases[0]}에서 행 무작위 분할 {random["substrate_mae"]:.2f}%p, 산과 아민을 모두 가린 분할 {unseen["substrate_mae"]:.2f}%p였다. 두 분할은 시험 반응과 학습 크기도 달라서 그 차이 전부를 새 기질의 영향으로 돌릴 수 없다. 각 표 아래에는 같은 시험 반응과 같은 학습 크기로 다시 비교한 값을 제시했다.')
        doc.add_paragraph(f'산과 아민이 모두 새로운 시험에서, 문헌에 기록된 조건을 입력으로 추가했을 때의 MAE는 {unseen["condition_mae"]:.2f}%p였고 학습 수율 중앙값만 사용했을 때는 {unseen["baseline_mae"]:.2f}%p였다. 중심 후보에서는 실제 반응 조건과 분리 수율을 짝지어 측정해야 조건별 우열을 판단할 수 있다.')
    for phase in phases:
        subset=[r for r in rows if r["phase"]==phase]
        doc.add_heading(phase,1).paragraph_format.page_break_before=True
        doc.add_paragraph("각 값은 완료된 분할의 중앙값이다. 수율 MAE 단위는 %p이며 작을수록 오차가 작다.")
        grid(doc,["분할","시드 수","기준선 MAE","기질만 MAE","조건 포함 MAE","조건 포함 R²"],[
            [r["design"],r["seeds"],f'{r["baseline_mae"]:.2f}',f'{r["substrate_mae"]:.2f}',f'{r["condition_mae"]:.2f}',f'{r["condition_r2"]:.3f}'] for r in subset])
        doc.add_paragraph("축합제 정확도와 최빈값 기준선은 같은 시험 행에서 계산했다. 클래스별 재현율의 단순 평균은 희귀 시약에도 동일한 가중치를 부여한다.")
        grid(doc,["분할","시험 행 중앙값","시약 정확도","최빈값 정확도","클래스 평균 재현율"],[
            [r["design"],f'{r["n_test"]:g}',f'{r["reagent_accuracy"]:.1%}',f'{r["majority_accuracy"]:.1%}',f'{r["reagent_macro_recall"]:.1%}'] for r in subset])
        for p in summary["matched_controls"]:
            if p["phase"]==phase:
                doc.add_paragraph(f'{p["design"]} 분할에서 기록 조건을 포함한 모델의 MAE는 대조군 대비 중앙값 {p["median_delta"]:+.2f}%p 차이가 났다. {p["seeds"]}개 짝 중 {p["higher_error"]}개에서 오차가 더 컸고, 차이의 범위는 {p["min_delta"]:+.2f}~{p["max_delta"]:+.2f}%p였다.')
    doc.add_heading("해석과 출처",1)
    if complete:
        doc.add_heading("새 기질에서 오차가 커지는 경향은 얼마나 일관적인가?",2)
        pairs = [p for p in summary["matched_controls"] if p["design"] == "두 기질 모두 미관측"]
        grid(doc,["자료와 지문 설정","MAE 차이 중앙값 (%p)","오차가 더 컸던 반복"],[
            [p["phase"], f'{p["median_delta"]:+.2f}', f'{p["higher_error"]} / {p["seeds"]}'] for p in pairs])
        doc.add_paragraph("각 값은 같은 시험 행을 쓴 두 모델의 오차를 먼저 뺀 뒤, 반복별 차이의 중앙값을 구한 결과다. 양수이면 산과 아민을 모두 가린 모델의 오차가 더 크다. 설정마다 반복 수가 다르고 일부 시드를 공유하므로 네 행을 독립 실험처럼 합산할 수 없다.")
        raw = first.get("두 기질 모두 미관측")
        control = first.get("두 기질 대조군")
        if raw and control:
            doc.add_paragraph(f'원자료에서 기질만으로 문헌에 기록된 축합제를 맞힌 비율은 두 기질을 가렸을 때 {raw["reagent_accuracy"]:.1%}, 대조군에서 {control["reagent_accuracy"]:.1%}였다. 가린 집합의 최빈 시약 기준선은 {raw["majority_accuracy"]:.1%}였다. 문헌의 선택을 일부 예측할 수 있어도, 중심 후보에서 어느 축합제가 더 높은 분리 수율을 주는지는 같은 기질로 확인해야 한다.')
    doc.add_paragraph("기질이 달라지면서 관측 조건과 수율 분포도 함께 달라질 수 있다. 이 결과는 공개 자료에 대한 새 모델의 검증이다. ASKCOS 또는 Parrot 자체의 정확도, 중심 후보의 실험 수율, 사람 효소에 대한 억제 활성은 별도 측정이 필요하다.")
    doc.add_paragraph("연구 자료 및 원논문  https://doi.org/10.5281/zenodo.17337589  ·  https://doi.org/10.1021/acsomega.6c01866")
    with TemporaryDirectory(dir=root) as tmp:
        path=Path(tmp)/"아마이드_후속검증.docx"
        doc.save(path);normalize_office_package(path);export(path)
        pdf=path.with_suffix(".pdf")
        if any(not (p.extract_text() or "").strip() for p in PdfReader(pdf).pages):
            raise ValueError("Empty page in supplement")
        os.replace(pdf,root/pdf.name);os.replace(path,root/path.name)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    main(parser.parse_args().root)
