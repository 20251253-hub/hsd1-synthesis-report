# 합성 모델 6종의 입력·실행·출력

아래 경로는 저장소 루트를 기준으로 읽는다. 저장된 대표 반응 7개의 입력은 `experiment/evaluation-3f08554b06f0/steps.json`이다. 각 행의 후보 ID, 단계, 반응 SMILES, 원래 경로 파일과 경로 인덱스로 결과를 연결한다. 새 후보는 목표 ID·입체화학을 포함한 SMILES·도구 폴더·새 출력 폴더를 `run_candidate.py`에 전달한다. 각 저장소의 가상환경·학습 모델·데이터가 필요하다. 원본을 받아 보관한 버전·체크포인트 및 검사용 해시는 모델 목록에 있다. [새 물질 실행 예](../../../README.md#새-물질-계산) · [실행 드라이버](../scripts/run_candidate.py) · [모델 목록](../../../experiment/model_manifest.json)

## 합성 경로

| 모델과 입력 | 실제 실행과 출력 | 보고서에서의 해석 |
|---|---|---|
| **AiZynthFinder** · 목표 분자 SMILES, `public-data/config.yml`, 확장·필터 정책 및 ZINC 재고 | 새 후보 실행기는 Python API에서 ZINC, USPTO 필터와 USPTO·RingBreaker 확장 정책을 선택해 `tree_search()`, `build_routes()`를 호출한다. 새 출력 폴더의 `routes.json`에 경로·시드·탐색 예산·선택 인덱스를 남긴다. 완결 경로를 선택하면 `steps.json`에 전구체→생성물 순서로 기록한다. 제출 당시의 다중 정책·깊이·시드 비교 원본은 `experiment/search_runs/`에 있다. | 반응이 한 단계 이상이고 모든 말단이 지정 재고에 있는 경로를 완결로 센다. 같은 경로가 여러 탐색에서 나올 수 있다. 재고 포함은 확인 시점의 구매 가능성이나 실험 성공을 보증하지 않는다. [AiZynthFinder 저장소](https://github.com/MolecularAI/aizynthfinder) |
| **SynthEx** · 미완결 경로에서 재고 밖에 남은 전구체 SMILES | 보관된 `methods/synthex_leaves.py`가 `AiZynthFinderLeafCompleter.search()`를 호출했다. 전구체별 최대 깊이 6, 반복 500회, 제한시간 180초, 시드 9010에서 로컬 보완 결과 4건을 저장했다. 각 전구체의 상태·트리·백엔드·오류는 `experiment/synthex_leaf_completion.json`에서 읽는다. | 보완된 전구체 3건, 미완결 1건이다. 이 실행은 SynthEx 내부의 AiZynthFinder 보완 모듈을 사용했다. 전체 LLM 경로 생성은 실행하지 않았다. 새 후보 기본 드라이버에도 이 별도 보완 단계는 포함되지 않는다. [SynthEx 제출 브랜치](https://github.com/schwallergroup/synthex/tree/submission) |

## 단계별 반응 조건

다음 네 모델의 입력은 대표 단계의 정방향 `반응물>>생성물` SMILES다. 새 후보 실행기는 단계 목록을 만든 뒤 각 모델 저장소를 작업 폴더로 삼아 그 저장소의 Python으로 `evaluate.py <모드> --output <새 결과 폴더>`를 실행한다. 아래 파일명은 그 결과 폴더 안에서 찾는다. 제출 당시 네 원본도 `experiment/evaluation-3f08554b06f0/`에 함께 있다. [호출 코드](../scripts/evaluate.py) · [대표 단계 원본](../../../experiment/evaluation-3f08554b06f0)

| 모델과 입력 | 실제 실행과 출력 | 보고서에서의 해석 |
|---|---|---|
| **ASKCOS context_recommender** · 반응 SMILES, 빈 `reagents`, 추천 수 `n_conditions=3` | `askcos` 모드는 저장소의 uvicorn 서비스를 로컬에서 시작하고 `/api/v2/condition/FP`에 JSON을 보낸다. `askcos.json`의 `proposals`에 조건 성분·온도·점수가 들어 있다. | 온도는 K이다. `amt`의 단위가 정해지지 않아 실험 당량으로 쓰지 않는다. 추천 점수는 예측 수율과 구별한다. FP와 별도로 저장한 GRAPH 실행을 혼합하지 않는다. [ASKCOS 저장소](https://gitlab.com/mlpds_mit/askcosv2/context_recommender) |
| **Parrot** · 텍스트 한 줄당 반응 SMILES 하나 | `parrot` 모드는 `inference.py`를 공개 USPTO 설정, CPU, 추론 배치 크기 1로 실행한다. `parrot.csv`에 순위와 촉매·용매·시약 슬롯, 빔 점수가 저장된다. 비교할 순위 범위를 먼저 정한다. | 이 설정의 출력에는 온도가 없다. 빈 슬롯은 기록 그대로 두며 점수를 ASKCOS 점수와 같은 척도로 비교하지 않는다. 입력 묶음을 바꾼 검증에서는 반응 순서를 고정했으므로 순서 효과를 결론 내릴 수 없다. [Parrot 저장소](https://github.com/wangxr0526/Parrot) |

## 단계별 수율

| 모델과 입력 | 실제 실행과 출력 | 보고서에서의 해석 |
|---|---|---|
| **Yield-BERT (rxn_yields)** · 대표 단계 반응 SMILES, 별도 Buchwald–Hartwig 시험용 반응 SMILES | `bert` 모드는 `FullCV_01_split_2768`의 체크포인트를 CPU에서 불러온다. `FullCV_01` 학습 수율의 표준편차와 평균으로 예측을 역변환한다. `yieldbert.json`에 체크포인트, 시험 오차, 단계별 `diagnostic_output_percent`와 `reportable_yield_percent`가 기록된다. | 시험 MAE는 해당 Buchwald–Hartwig 시험 반응에 대한 값이다. 다른 반응군·조건 생략 입력의 수치를 중심 후보의 실험 수율로 해석할 근거가 없다. [Yield-BERT 저장소](https://github.com/rxn4chemistry/rxn_yields) |
| **DRFP + 랜덤 포레스트** · 대표 단계 반응 SMILES와 AZ ELN 공개 분할의 지문·수율 | `drfp` 모드는 2,048비트 DRFP(반경 3, 고리·수소 포함)를 만들고, 공개 분할 1의 train·valid 577행에 학습한 나무 1,000개 회귀기(시드 42)로 추론한다. `drfp.json`에 단계별 모델 출력과 225개 시험 행의 성능이 들어 있다. 학습과 시험 입력의 중복·근접 유사도 평가는 `experiment/evaluation/coverage.json`에 있다. | DRFP는 지문이며 수율값은 회귀기가 낸다. 학습 입력과 같은 시험 행이 있을 수 있으므로 전체 및 중복 제외 평가의 분모를 함께 쓴다. 중심 후보의 모델 출력과 실험 분리 수율은 구분하고, 확인되지 않은 단계 수율을 곱해 전체 수율을 만들지 않는다. [DRFP 저장소](https://github.com/reymond-group/drfp) |
