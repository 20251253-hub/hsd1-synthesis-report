# 특발성 두개내압 항진증의 11β-HSD1 억제 후보 3종에 대한 합성 가능성 평가

제출 본문은 세 후보 중 CHEMBL4909099의 아마이드 형성과 Boc 제거를 중심으로 경로·조건·수율 모델의 적용 범위와 문헌 기전을 다룬다. 후속 부록은 산과 아민이 학습 자료에 없을 때의 예측 오차를 검증한 별도 계산 자료다. [제출 본문 PDF](report/final.pdf) · [Word](report/final.docx) · [검토 기록](report/submission-checks.json)

**교수자 재현** · Windows x64에서 저장소 ZIP을 풀고 **`reproduce-all.cmd`를 한 번 더블클릭**한다. 첫 실행에는 인터넷 연결이 필요하다. 개인 API 키 없이 본문을 저장된 실험과 Solar의 두 작성 응답에서 재생성하고, 후속 부록은 448개 분할 기록에서 다시 집계한다. 새 출력은 `runs/` 아래에 저장되며 본문의 PDF·Word 및 근거 파일 9개, 부록의 PDF·Word·CSV·JSON을 배포본 해시와 대조한다. 모델 재학습 절차는 [후속 실험 방법](methods/amide_holdouts.md)에 있다.

[후속 부록 PDF](report/amide-review/amide-holdouts.pdf) · [Word](report/amide-review/amide-holdouts.docx) · [448개 분할의 점수 CSV](report/amide-review/split_metrics.csv)

AI 유기합성학 기말 프로젝트. 중심 후보 CHEMBL4909099에서 아마이드 형성과 Boc 제거로 이어지는 2단계 경로를 검토하고 두 비교 후보의 결과를 함께 제시한다. 공간을 많이 차지하는 모델 환경은 외부 저장소로 참조한다.

- [제출용 보고서 PDF](report/final.pdf) · [Word 파일](report/final.docx) · [Solar Pro 4 생성 기록](report/solar-run.md)
- [Solar Pro 4 보고서 스킬](skill/synthesis-report/SKILL.md)
- [실행 결과와 근거 색인](experiment/결과요약.md)
- [검산 자료집 PDF](report/evidence-preview.pdf) · [Word 파일](report/evidence-preview.docx)
- [단계별 반응](report/tables/route_steps.csv) · [조건 모델 상위 3개](report/tables/conditions_top3.csv) · [수율 진단표](report/tables/yield_diagnostics.csv)
- [모델별 저장소 URL·버전·체크포인트 해시](experiment/model_manifest.json)
- [야간 탐색·입체화학·검증 계산에 사용한 원본 스크립트](methods)

## 새 복제본에서 보고서 재현

Windows 10/11 x64에서 ZIP을 풀거나 저장소를 복제한 후 **`run-report.cmd`를 한 번 실행**한다. 첫 실행에는 인터넷이 필요하다. 본문을 새로 작성하려면 자신의 Upstage API 키를 숨김 입력란에 넣는다. 키 없이 제출본을 그대로 재현하려면 입력란에서 Enter를 누른다. Python과 보고서 라이브러리는 사용자 폴더에 준비되며 Microsoft Word는 필요하지 않다. 독립 작성 시 OpenCode를 자동으로 준비하고 Solar API를 호출한다. 본문 검산에서 오류가 확인될 경우 빈 환경에서 한 번 더 작성하며, 각 호출에 계정 요금이 적용될 수 있다.

기본 실행은 매번 빈 폴더에서 출발한다. 저장소의 `report/`와 이전 세션을 입력에서 제외하고 351회 탐색 원본을 검산해 표를 다시 만들며, 새 Solar Pro 4 세션이 본문을 작성한다. 완성된 DOCX와 PDF, 표, 본문, 생성 기록은 콘솔에 표시되는 `runs/<실행 시각>-<구분값>/`에 함께 저장된다. 같은 입력으로 생성한 서술은 실행마다 표현이 달라질 수 있다.

제출본이 포함된 GitHub ZIP에서는 같은 한 번의 실행으로 두 파일을 확인할 수 있다. `runs/<실행>/final.pdf`에는 방금 Solar가 작성한 본문이 실린다. 이 독립 작성이 끝난 뒤, 별도의 빈 폴더에서 실험 자료와 표·그림을 다시 계산하고 제출 당시 Solar 원문의 해시를 확인해 `runs/<실행>/submission/final.pdf`를 조판한다. 실행기는 두 결과의 수치·구조 그림이 같은지, 두 번째 DOCX와 PDF가 제출본과 바이트까지 같은지 자동으로 검사한다. 과거 보고서가 전혀 없는 복사본에서도 첫 번째 보고서는 작성할 수 있다.

API 키 없이 제출 당시 결과만 재현할 때는 `run-report.cmd -Replay`를 실행한다. 이 모드의 결과는 `runs/<실행>/final.pdf`에 저장된다.

12월 7일 제출본은 PDF 7쪽, 이 PC의 Microsoft Word 출력 8쪽이며 표 9개와 그림 3개를 담았다. PDF 3–4쪽은 공개 자료의 기질 일치와 수율 예측 오차, 5쪽은 출발물질 대안·이론 질량·HATU 구조, 6쪽은 단계별 전자 이동·형식전하·시약 역할, 7쪽은 도구와 출처다. [문헌 기질 대조](experiment/evaluation/amide-literature-check.json) · [HATU 원자료 레코드](experiment/evaluation/hatu-literature.json) · [수율 시험 분할](experiment/evaluation/coverage.json)

새로 작성할 때 Solar Pro 4가 `study_verify`를 호출해 Python으로 원자료를 검산한다. 같은 세션이 경로 집계의 대상, 수율 기준선의 분할 범위, 중성 아마이드 생성의 전하 수지를 다시 점검한다. 원 응답, 교정 응답, 작성 지침과 해시를 함께 보존하며 검토자는 제출 문장을 수동 편집하지 않는다. [작성 기록](report/solar-run.md) · [원 응답](report/authoring/initial-response.json) · [세 문단의 Solar 재작성 응답](report/authoring/scope-response.json) · [재검토 프롬프트](skill/synthesis-report/references/review-scope.md)

기존 보고서를 제외한 복사본에서 새 Solar 세션으로 작성한 후 같은 Windows PC에서 빈 도구 캐시로 제출본을 복원했다. 재생성된 검산 JSON 2개, CSV 4개, 그림 3개, PDF 및 DOCX는 이 제출본의 파일과 각각 바이트까지 일치했다. [파일별 SHA-256](report/verification.json)

[12월 6일 판본의 독립 재실행 기록](reproducibility.json)에는 당시 코드 버전과 원본 모델의 수치 비교가 담겨 있다. 세 후보의 대표 7단계에서 두 조건 모델의 1순위가 다시 일치했다. 12월 7일 판본의 원문 대조·쪽수·SMILES 재실행 결과는 [최종 검토 기록](report/submission-checks.json)에 있다. 대안 반응 29개의 Parrot 순위 비교에는 [원래의 6개 묶음](experiment/branch_review)과 [29개를 한꺼번에 입력한 결과](experiment/parrot_batch_check)를 사용했다.

### 개별 검산 명령

문헌 대조를 독립적으로 확인하려면 [저자 공개 ZIP](https://doi.org/10.5281/zenodo.17337589)을 받은 뒤 RDKit이 설치된 Python에서 `python methods/check_amide_substrates.py "<받은 ZIP 경로>"`를 실행한다. 아카이브와 내부 데이터의 해시를 확인하고 산·아민 및 HATU 기록을 원본 CSV에서 다시 집계한다. 스킬의 수치 서술 검사는 보고서 환경에서 `python methods/test_report_comparisons.py`로 실행할 수 있다.

아래 명령은 Windows x64 저장소 루트에서 Python 3.11로 개별 실행할 때 사용한다. 경로 검산은 표준 라이브러리로 수행한다. 문서와 구조 그림을 함께 만들 때는 고정 버전 패키지 목록을 사용한다.

```powershell
python skill/synthesis-report/scripts/prepare.py
python -m pip install --require-hashes -r skill/synthesis-report/scripts/report-requirements.txt
python skill/synthesis-report/scripts/render.py
```

이 명령은 저장된 실험에서 표와 검토용 DOCX를 재생성한다. 최종 보고서는 OpenCode 등 수업 환경에서 Solar Pro 4를 선택한 뒤 다음처럼 요청한다.

> skill/synthesis-report/SKILL.md를 읽고 원본을 검산해 줘. CHEMBL4909099의 합성 경로를 중심으로 보고서를 작성하고 final.docx와 final.pdf를 만들어 줘.

실험 폴더에는 351회의 탐색 원본과 모델 출력이 있다. 계산 시 사용한 공개 재고에서 완결된 경로와 실험적 수율 확보는 별개다. 보고 수율은 미확정이다.

표 1의 도킹 점수는 후보별 GNINA 포즈 5개 중 CNNscore가 가장 높은 첫 포즈의 minimizedAffinity 값이다. [원본 SDF 3개](experiment/docking/poses)에 포즈 15개와 점수 필드가 들어 있다. 보고서 실행 시 각 파일의 해시, 포즈 수, 선택된 포즈의 세 점수 필드를 후보 선정표와 대조한다.

## 새 물질 계산

모델을 다시 돌릴 때는 `--tools-root` 아래에 모델별 가상환경과 데이터를 준비한다. 정확한 패키지 버전과 모델 파일은 모델 목록에 기록돼 있다. AiZynthFinder·SynthEx·DRFP에는 Python 3.11, 나머지 모델에는 Python 3.8을 사용했다. 하위 폴더 이름은 `합성경로/aizynthfinder`, `합성경로/synthex`, `합성조건/context_recommender`, `합성조건/Parrot`, `산출율/rxn_yields`, `산출율/drfp`이다.

아래 PowerShell 예시는 저장소가 기존 도구 폴더 바로 아래 있을 때 중심 후보를 새 폴더에 다시 계산한다. AiZynthFinder의 ONNX 정책·재고·필터 파일과 `public-data/config.yml`, ASKCOS와 Parrot의 학습된 모델과 조회 데이터가 필요하다. 새 물질은 ID와 SMILES를 바꾼다.

```powershell
$models = (Resolve-Path ..).Path
& "$models\합성경로\aizynthfinder\.venv\Scripts\python.exe" skill/synthesis-report/scripts/run_candidate.py --tools-root $models --id CHEMBL4909099 --smiles "N[C@H]1CN(C(=O)Cc2ccc3cccnc3c2)CC12CCC2" --output runs/check-01
```

새 입력 드라이버는 기본 경로 탐색 후 완결 경로가 있으면 ASKCOS·Parrot·Yield-BERT·DRFP를 실행한다. 완결 경로가 없으면 탐색 결과를 저장하고 종료한다. 351회 야간 비교와 SynthEx 로컬 중간체 탐색은 별도 실험이었다. 보고서는 보관된 원본에서 재현한다.

새 입력의 자료집은 `python skill/synthesis-report/scripts/render.py --case runs/check-01`로 만든다. `methods/`에는 야간 계산 당시 사용한 스크립트를 그대로 보관했다. 이 스크립트의 상대경로는 당시 도구와 입력 파일의 배치를 따른다.
