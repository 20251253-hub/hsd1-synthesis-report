---
name: synthesis-report
description: 11β-HSD1 후보의 합성 경로와 단계별 조건·수율 모델 근거를 검산하고 Solar Pro 4로 AI 유기합성학 보고서를 생성한다.
---

# AI 유기합성학 보고서

저장소 루트에서 작업한다. 보관된 세 후보를 재현할 때는 `python skill/synthesis-report/scripts/prepare.py`를 실행한다. 입력 구조는 `experiment/inputs.json`, 선정 기록은 `experiment/finalists.csv`, 재생성된 숫자는 `report/evidence.json`과 `report/tables/`에 있다. 다른 물질을 요청받으면 README의 새 입력 절차로 별도 결과 폴더를 만든다. 새 물질의 결과를 세 후보에 대한 기존 보고서 수치와 섞지 않는다.

## 근거 읽기

- **선정 근거**. 중심 물질 CHEMBL4909099의 2단계 경로를 설명한다. 나머지 두 후보는 경로 길이 및 탐색 성공 빈도의 비교 대상으로 쓴다. 활성·도킹은 후보 선정의 배경이며, 이 과제에서는 억제 활성이나 치료 효과를 측정하지 않았다.
- **합성 경로**. `route_steps.csv`의 정방향 순서와 원본 트리의 인덱스를 유지한다. 중심 후보의 첫 단계는 카복실산과 고리 아민의 아마이드 형성이고 두 번째는 Boc 보호기 제거다. `report/figures/main_route.png`와 대조한다. 완결 기준은 사용한 ZINC 재고에 말단이 모두 포함되는 것이다. CHEMBL3471843의 미지정 입체중심, 직접 4단계 경로와 중간체 보완 8단계 경로를 구별한다.
- **반응 조건**. `conditions_top3.csv`에서 ASKCOS FP와 Parrot의 순위를 각각 읽는다. ASKCOS 온도 단위는 K다. Parrot의 현재 설정에는 온도 출력이 없다. 상위 3개 조합에서 공통 성분이 나와도 두 모델이 하나의 완전한 조건 조합에 합의했다고 쓰지 않는다.
- **수율과 한계**. `yield_diagnostics.csv`의 원시 수치와 보고 가능한 수율을 분리한다. 조건 미확정 및 적용 범위 문제로 대표 경로의 보고 수율은 미확정이다. 시험 세트 MAE는 %p로 표기하고 서로 다른 데이터셋의 오차를 모델 순위로 해석하지 않는다. SynthEx의 실제 실행 범위는 로컬 중간체 탐색이다. Gemini 또는 Solar 기반의 실시간 전략 생성 성공을 주장하지 않는다.

## 문서 생성

보관된 세 후보를 다룰 때는 첫 단락에서 IIH 및 11β-HSD1을 연구 배경으로 소개하고, 중심 후보와 1단계 비교 후보를 함께 설명한다. `experiment/finalists.csv`의 `selected_model`, `pred_pIC50`, `affinity`와 경로 표를 대조해 어떤 판단에 어떤 값이 쓰이는지 밝힌다. 선택의 한계는 중심 후보의 `herg_risk_flag`와 `low_similarity_flag`에서 확인한다. 이 값은 모델의 신호이고, 후보의 실측 활성·안전성은 이 실험에서 확인하지 않았다.

중심 후보의 각 반응에서 무엇이 결합하거나 제거되는지 구조 그림에 맞춰 설명한다. 조건 절에는 각 단계에서 두 모델의 1순위 조합을 별개로 제시하고, ASKCOS가 반환한 온도와 단위를 적는다. 성분의 이름은 구조와 대응이 확인될 때만 사용한다. 두 모델의 점수는 각 모델 안에서 순위를 읽는 데 쓴다. 마지막에는 실험으로 확인할 사항과 그 이유를 해당 단계에 연결한다. 경로와 조건의 제안, 시험 세트 오차, 후보의 실제 수율을 읽는 사람이 구별할 수 있어야 한다.

새 물질은 새 폴더의 `routes.json`, `steps.json` 및 조건·수율 출력을 읽어 그 입력에 맞는 서술을 쓴다. 완결 경로가 없으면 예산과 실패 상태를 기록한다. 같은 폴더에 `solar-text.json`을 저장한 뒤 렌더 명령에 `--case <새 결과 폴더> --solar-text <새 결과 폴더>/solar-text.json`을 사용한다. 아래 기본 경로는 보관된 세 후보의 제출본에 쓴다.

최종 서술을 작성하는 세션의 모델로 **Solar Pro 4**를 선택한다. `experiment/결과요약.md`를 근거 색인으로 활용하고, 표와 그림의 해석을 직접 작성한다. 한국어 본문을 UTF-8 `report/solar-text.json`에 저장한다. 최상위 키는 정확히 `선정 근거`, `합성 경로`, `반응 조건`, `수율과 한계` 네 개이며 각각 한두 단락의 문자열이다. 실행한 서비스·모델 식별자·실행일을 세션에서 확인해 `report/solar-run.md`에 기록한다. 인증 정보는 제외한다.

`python skill/synthesis-report/scripts/render.py --solar-text report/solar-text.json`으로 표·그림과 결합한다. Windows Word에서는 `& .\skill\synthesis-report\scripts\export_pdf.ps1 .\report\final.docx`로 PDF를 만든다. PDF에서 본문의 후보 ID·단계 순서·조건·온도·모델 오차를 해당 원본 행과 대조한다. 구조 그림의 반응 방향, 한글과 표의 가독성, 20쪽 이내인지도 확인한다. 서술이나 표시가 잘못됐으면 원본 실험과 생성된 본문을 보존하고 이 스킬의 지침 또는 렌더링 스크립트를 수정해 Solar Pro 4로 재생성한다. `evidence-preview` 파일은 제출 전 검토용이다.
