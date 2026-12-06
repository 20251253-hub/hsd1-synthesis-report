"""Build in a new workspace from archived experiments; publish only verified outputs."""
import argparse
import base64
import csv
from datetime import datetime, timezone
import getpass
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import urllib.request
from uuid import uuid4
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from pypdf import PdfReader
from docx import Document

from export_portable_pdf import export
from condition_labels import components


ROOT = Path(__file__).resolve().parents[3]
SKILL = Path("skill/synthesis-report")
SECTIONS = ("선정 근거", "합성 경로", "반응 조건", "수율과 한계")
MODEL = "upstage/solar-pro4"
CLI_VERSION = "1.19.6"
CLI_PACKAGE = f"https://registry.npmjs.org/opencode-windows-x64/-/opencode-windows-x64-{CLI_VERSION}.tgz"
CLI_SHA512 = "qCh34hNhX4yaNmOfXZXjxbai5Y/HXgTgWKaTk/5TfDEAs+0QWr9OFiebJU/J3tvZnCLktjsEMAXJsoYwKI2mxg=="


class NarrativeError(ValueError):
    """A new model session can resolve an invalid or inconsistent narrative."""


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def skill_digest(text):
    # read_text uses universal newlines, exactly as the text sent to Solar.
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_office_package(path):
    """ZIP entry timestamps describe the packager, not the submitted document."""
    staged = path.with_suffix(".normalized")
    with ZipFile(path) as source, ZipFile(staged, "w") as output:
        for name in sorted(source.namelist()):
            entry = ZipInfo(name, (2000,1,1,0,0,0))
            entry.compress_type = ZIP_DEFLATED
            output.writestr(entry, source.read(name))
    staged.replace(path)


def read_json(path):
    return json.loads(path.read_bytes())


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def prepare_opencode(cache):
    target = cache / f"opencode-{CLI_VERSION}" / "opencode.exe"
    if target.exists():
        return target
    if sys.platform != "win32":
        raise SystemExit("This bootstrap ships OpenCode for Windows x64.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache) as temp:
        archive = Path(temp) / "opencode.tgz"
        with urllib.request.urlopen(CLI_PACKAGE, timeout=90) as response, archive.open("wb") as out:
            shutil.copyfileobj(response, out)
        with archive.open("rb") as src:
            digest = hashlib.file_digest(src, "sha512").digest()
        if base64.b64encode(digest).decode() != CLI_SHA512:
            raise ValueError("OpenCode package digest mismatch")
        with tarfile.open(archive) as package:
            binary = next(e for e in package if e.isfile() and e.name.endswith("/opencode.exe"))
            staged = Path(temp) / "opencode.exe"
            with package.extractfile(binary) as src, staged.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        # Windows renames are create-only here. Another verified download may have won.
        try:
            staged.rename(target)
        except (FileExistsError, PermissionError):
            if not target.is_file():
                raise
    return target


def execute(work, script, *args):
    subprocess.run([sys.executable, str(work / SKILL / "scripts" / script), *args], cwd=work, check=True)


def compact_evidence(work):
    report = work / "report"
    data = read_json(report / "evidence.json")
    selections = []
    for r in read_csv(work/"experiment/finalists.csv"):
        predictor = {"rf":"랜덤 포레스트"}.get(r["selected_model"],r["selected_model"])
        selections.append({"후보":r["id"],"활성 예측기":predictor,
                           "예측 pIC50":round(float(r["pred_pIC50"]),2),
                           "안전성 해석":"hERG 억제 가능성" if r["herg_risk_flag"]=="1" else "hERG 예측 경고 기준 미달",
                           "활성 예측의 훈련 범위":"훈련 화합물과 구조 유사도가 낮음" if r["low_similarity_flag"]=="True" else "낮은 구조 유사도 경고 기준 미달"})
    conditions = []
    for r in read_csv(report/"tables/conditions_top3.csv"):
        if r["id"] == data["main_candidate"] and r["rank"]=="1":
            conditions.append({"단계":r["step"],"모델":r["model"],"1순위":components(r),
                               "제안 온도":f'{float(r["temperature_K"]):.2f} K' if r["temperature_K"] else "이 설정에서 미출력"})
    coverage = read_json(work/"experiment/evaluation/coverage.json")
    overlap = next(row for row in coverage["split_overlap_checks"] if row["split"] == 1)
    novel = overlap["no_identical_training_input"]
    extension = read_json(work/"experiment/frontier/closed_tree.json")
    literature = read_json(work/"experiment/evaluation/amide-literature-check.json")
    direct = next(c["steps"] for c in data["candidates"] if c["id"] == extension["id"])
    az = data["test_metrics"]["DRFP-RF"]
    counts = literature["counts"]
    citations = {
        "합성 경로": [f"직접 경로 {direct}단계", f"중간체 연결 경로 {len(extension['forward_reactions'])}단계"],
        "반응 조건": [f"{literature['unique_reaction_ids']:,}건", f"같은 산 {counts['exact_acid']}건", f"같은 아민 {counts['exact_amine']}건"],
        "수율과 한계": [f"전체 {overlap['test_rows']}건(MAE {az['test_mae_points']:.2f}%p, R² {az['test_r2']:.3f})",
                     f"중복 {overlap['overlapping_test_rows']}건 제외 후 {novel['n_test']}건(MAE {novel['mae_points']:.2f}%p, R² {novel['r2']:.3f})"],
    }
    return {"중심 후보": data["main_candidate"],"선정 기록": selections, "대표 경로와 재고 완결 탐색": [
                {"후보":c["id"],"분류":"중심 후보" if c["id"]==data["main_candidate"] else "비교 후보",
                 "대표 경로의 총 단계 수":c["steps"],"시도 횟수":c["total_runs"],
                 "그중 재고 완결 경로가 한 개 이상 나온 횟수":c["solved_runs"]}
                for c in data["candidates"]],
            "중심 후보의 조건":conditions,"대표 경로의 보고 수율":"미확정", "절별 정량 표기":citations,
            "별도 연결 경로":{"후보":extension["id"],"재고 밖 중간체":extension["missing_precursor"],
                         "연결 후 총 단계":len(extension["forward_reactions"])},
            "공개 아마이드 결합 자료 대조":{"문헌":literature["paper"],"자료":literature["source"],
                "대조한 반응":literature["unique_reaction_ids"],"같은 산":literature["counts"]["exact_acid"],
                "같은 아민":literature["counts"]["exact_amine"]},
            "DRFP-RF AZ 분할 1 중복 제외":{"전체 시험 행":overlap["test_rows"],
                "학습에 쓰인 train·valid 입력과 동일한 시험 행":overlap["overlapping_test_rows"],
                "잔여 행":novel["n_test"],"잔여 MAE (%p)":round(novel["mae_points"],2),
                "잔여 결정계수":round(novel["r2"],3)},
            "AZ 시험 분할 최근접 유사도 5백분위":round(coverage["test_nearest_similarity_quantiles"]["p05"],3),
            "중심 단계의 AZ 훈련 반응 최근접 유사도":[round(r["max_training_similarity"],3) for r in coverage["steps"]
                                                    if r["id"]==data["main_candidate"]],
            "공개 시험 분할":[{"모델":k,"시험 데이터": {"Yield-BERT":"Buchwald–Hartwig FullCV_01",
                         "DRFP-RF":"AstraZeneca ELN 공개 분할 1"}[k],"시험 반응 수":v["test_count"],"MAE (%p)":round(v["test_mae_points"],2),
                          "결정계수":round(v["test_r2"],3)} for k,v in data["test_metrics"].items()]}


def generate(work, cache, key, feedback=None):
    exe = prepare_opencode(cache)
    # The model sees only the current skill and verified inputs, never a previous report or session.
    agent = work / "author"
    agent.mkdir()
    evidence = agent / "verified-evidence.json"
    dump(evidence, compact_evidence(work))
    cfg = agent / "opencode.json"
    author_skill = (work/SKILL/"SKILL.md").read_text(encoding="utf-8")
    dump(cfg, {
        "model": MODEL, "enabled_providers":["upstage"], "share":"disabled",
        "permission":{"*":"deny"},
        "agent":{"report-author":{"description":"Korean organic synthesis report author","mode":"primary",
                    "temperature":0,"prompt":"당신은 유기화학 기말 연구보고서의 저자다. 아래 스킬을 집필 지침으로 따른다. 사실은 제공된 자료에서 확인하고, 한국어 산문은 직접 구성한다.\n\n"+author_skill}},
        "provider":{"upstage":{"npm":"@ai-sdk/openai-compatible","name":"Upstage",
            "options":{"baseURL":"https://api.upstage.ai/v1","apiKey":"{env:UPSTAGE_API_KEY}"},
            "models":{"solar-pro4":{"name":"Solar Pro 4","limit":{"context":131072,"output":8192}}}}}
    })
    env = dict(os.environ, UPSTAGE_API_KEY=key, OPENCODE_CONFIG=str(cfg), OPENCODE_DISABLE_AUTOUPDATE="1",
               XDG_CONFIG_HOME=str(agent/"config"), XDG_DATA_HOME=str(agent/"data"),
               XDG_STATE_HOME=str(agent/"state"), XDG_CACHE_HOME=str(cache/"opencode-cache"))
    # Give the text directly to the provider; an attachment may require a file-reading tool.
    prompt = ("다음은 이번 독립 실행에서 검산한 실험 자료다. 기말 보고서에 들어갈 네 절을 작성해 "
              "JSON 객체 하나로 반환하라.\n\n"+evidence.read_text(encoding="utf-8")+
              "\n각 절의 결론을 쓰기 전에 ‘절별 정량 표기’의 비교 대상·건수·측정값을 빠짐없이 짝지어라. "
              "1단계 조건은 모델 이름을 먼저 쓰고 그 모델의 시약과 용매를 이어서 설명하라.")
    if feedback:
        prompt += "\n이전 독립 생성에서 검산에 실패한 항목은 다음과 같다. 이번에는 원자료로 이 항목을 확인하라. "+feedback
    result = subprocess.run([str(exe),"run","--format","json","--model",MODEL,"--agent","report-author","--",prompt],
                            cwd=agent,env=env,capture_output=True,encoding="utf-8",timeout=360)
    events = [json.loads(line) for line in result.stdout.splitlines() if line.strip().startswith("{")]
    errors = [e.get("error", {}) for e in events if e.get("type")=="error"]
    if result.returncode or errors:
        status = [(e.get("name"), e.get("data",{}).get("statusCode")) for e in errors]
        raise RuntimeError(f"OpenCode did not generate a report (exit {result.returncode}, {status}).")
    text = "".join(e["part"]["text"] for e in events if e.get("type")=="text").strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n",1)[1].rsplit("```",1)[0].strip()
    try:
        sections = json.loads(text)
    except json.JSONDecodeError as error:
        raise NarrativeError("Solar did not return a JSON object") from error
    if not isinstance(sections,dict) or set(sections)!=set(SECTIONS) or any(not isinstance(v,str) or not v.strip() for v in sections.values()):
        raise NarrativeError("Solar did not return four complete narrative sections")
    narrative = work/"report/solar-text.json"
    narrative.write_text(text+"\n",encoding="utf-8",newline="\n")
    usage = [e["part"]["tokens"] for e in events if e.get("type")=="step_finish"]
    session = next(e["sessionID"] for e in events if e.get("sessionID"))
    return {"provider":"Upstage Console","model":MODEL,"opencode_version":CLI_VERSION,
            "session":session,"finished_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "skill_sha256":skill_digest(author_skill),"skill_hash_format":"UTF-8 LF","evidence_sha256":sha(evidence),
            "narrative_sha256":sha(narrative),"token_usage":usage}


def build(work, cache, replay, key=None, feedback=None):
    shutil.copytree(ROOT/"experiment",work/"experiment")
    shutil.copytree(ROOT/SKILL,work/SKILL,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    report = work/"report"
    execute(work,"prepare.py")
    execute(work,"route_figure.py")
    if replay:
        published = ROOT/"report"
        if not (published/"solar-run.json").is_file():
            raise ValueError("No published Solar generation record for exact replay")
        meta = read_json(published/"solar-run.json")
        if sha(published/"solar-text.json") != meta["narrative_sha256"]:
            raise ValueError("Published Solar narrative hash mismatch")
        skill_text = (work/SKILL/"SKILL.md").read_text(encoding="utf-8")
        hashes = {skill_digest(skill_text)}
        if "skill_hash_format" not in meta:
            hashes.add(skill_digest(skill_text.replace("\n","\r\n")))
        if meta["skill_sha256"] not in hashes:
            raise ValueError("The published narrative was generated with a different skill")
        rebuilt_input = work/"verified-evidence.json"
        dump(rebuilt_input, compact_evidence(work))
        if sha(rebuilt_input) != meta["evidence_sha256"]:
            raise ValueError("Published Solar evidence differs from the rebuilt author input")
        shutil.copyfile(published/"solar-text.json",report/"solar-text.json")
    else:
        meta = generate(work,cache,key,feedback)
    dump(report/"solar-run.json",meta)
    record = (f"# Solar Pro 4 작성 기록\n\n- 제공자: {meta['provider']}\n- 모델: `{meta['model']}`"
              f"\n- OpenCode: {meta['opencode_version']}\n- 생성 시각(UTC): {meta['finished_utc']}"
              f"\n- 세션: `{meta['session']}`\n- 스킬 SHA-256: `{meta['skill_sha256']}`"
              f"\n- 검산 입력 SHA-256: `{meta['evidence_sha256']}`\n- 본문 SHA-256: `{meta['narrative_sha256']}`\n")
    (report/"solar-run.md").write_text(record,encoding="utf-8",newline="\n")
    execute(work,"render.py","--solar-text",str(report/"solar-text.json"))
    normalize_office_package(report/"final.docx")
    export(report/"final.docx")
    verify_documents(report)
    if replay:
        reference = read_json(ROOT/"report/verification.json")
        rebuilt = read_json(report/"verification.json")
        for field in ("artifacts_sha256","docx_sha256","pdf_sha256"):
            if reference[field] != rebuilt[field]:
                raise ValueError(f"Published report replay differs: {field}")
        print("Replay matches the published evidence, DOCX and PDF (SHA-256).",flush=True)
    return report


def verify_comparisons(prose, evidence):
    """Read labelled values in context, including common Korean particles and numeric formats."""
    route = prose["합성 경로"]
    extension = evidence["별도 연결 경로"]
    comparator = extension["후보"]
    direct = next(r["대표 경로의 총 단계 수"] for r in evidence["대표 경로와 재고 완결 탐색"] if r["후보"] == comparator)
    comparison = route.partition(comparator)[2]
    for label, steps in (("직접", direct), ("중간체", extension["연결 후 총 단계"])):
        match = re.search(label + r"[^.!?]{0,100}?(\d+)\s*단계", comparison)
        if not match or int(match[1]) != steps:
            raise NarrativeError(f"Incorrect or missing {label} route length for {comparator}")

    condition = prose["반응 조건"].replace(",", "")
    proposals = evidence["중심 후보의 조건"]
    first_phase = re.split(r"2\s*단계", condition, maxsplit=1)[0]
    mentions = list(re.finditer(r"ASKCOS(?:\s*FP)?|Parrot", first_phase, flags=re.I))
    descriptions = {"ASKCOS FP": [], "Parrot": []}
    for index, match in enumerate(mentions):
        end = mentions[index + 1].start() if index + 1 < len(mentions) else len(first_phase)
        model = "Parrot" if match[0].lower() == "parrot" else "ASKCOS FP"
        descriptions[model].append(first_phase[match.end():end].lower().replace("dcm", "디클로로메탄"))
    for row in proposals:
        if row["단계"] == "1" and not any(
                all(term.lower() in description for term in row["1순위"])
                for description in descriptions[row["모델"]]):
            raise NarrativeError(f"Check the first-step reagent and solvent assignment for {row['모델']}")
    proposed = [float(r["제안 온도"].split()[0]) for r in proposals if r["모델"] == "ASKCOS FP"]
    reported = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*K\b", condition, flags=re.ASCII)]
    if reported != proposed:
        raise NarrativeError("Report both ASKCOS temperatures in step order and Kelvin")
    if re.search(r"Parrot(?:의|은|는|이|가|에서)?\s*(?:온도(?:는|가)?\s*)?(?:약\s*)?\d+(?:\.\d+)?\s*K", condition):
        raise NarrativeError("Parrot does not return a temperature in this model configuration")
    study = evidence["공개 아마이드 결합 자료 대조"]
    if str(study["대조한 반응"]) not in condition or any(k not in condition for k in ("HATU","EDC")):
        raise NarrativeError("Missing substrate comparison or coupling agents")
    joint = re.search(r"산(?:과|·| 및)\s*(?:같은 |동일한 )?아민[^.!?\d]{0,20}?(\d+)\s*건", condition)
    for role in ("산", "아민"):
        own = re.search(r"(?:같은|동일한|일치한)\s*(?:카복실)?"+role+r"(?:은|는|도|이|가)?\s*(\d+)\s*건", condition)
        count = own or joint
        if not count or int(count[1]) != study["같은 "+role]:
            raise NarrativeError(f"Incorrect exact-match count for {role}")

    az = next(row for row in evidence["공개 시험 분할"] if row["모델"] == "DRFP-RF")
    overlap = evidence["DRFP-RF AZ 분할 1 중복 제외"]
    az_text = prose["수율과 한계"].partition("DRFP")[2].replace(",", "")
    for label, expected in ((r"MAE|평균\s*절대\s*오차", [az["MAE (%p)"], overlap["잔여 MAE (%p)"]]),
                            (r"R²|R\^2|결정계수", [az["결정계수"], overlap["잔여 결정계수"]])):
        values = re.findall(r"(?:"+label+r")(?:는|은|가|이|값|:|\s)*([−-]?\d+(?:\.\d+)?)", az_text)
        distinct_runs = [v for v, _ in groupby(float(x.replace("−","-")) for x in values)]
        if not distinct_runs or distinct_runs != expected * (len(distinct_runs) // 2):
            raise NarrativeError(f"Incorrect full or overlap-excluded DRFP {label}")
    counts = [int(x) for x in re.findall(r"(\d+)\s*(?:개|건|행|반응)",az_text)]
    target = [overlap["전체 시험 행"],overlap["학습에 쓰인 train·valid 입력과 동일한 시험 행"],overlap["잔여 행"]]
    relevant = [n for n in counts if n in target]
    labelled = [int(x) for x in re.findall(r"잔여(?:\s*시험)?(?:\s*행)?\s*(\d+)\s*(?:개|건|행)",az_text)]
    excluded = [int(x) for x in re.findall(r"(\d+)\s*(?:개|건|행)(?:을|를)?\s*제외",az_text)]
    if ([n for n, _ in groupby(relevant)][:3] != target or
            any(n != target[2] for n in labelled) or any(n != target[1] for n in excluded)):
        raise NarrativeError("Incorrect full, excluded or retained test counts")


def verify_documents(report):
    pages = PdfReader(report/"final.pdf").pages
    page_text = [p.extract_text() or "" for p in pages]
    if not 1 <= len(pages) <= 20 or any(not text.strip() for text in page_text):
        raise ValueError("Invalid PDF length or empty page")
    doc = Document(report/"final.docx")
    if len(doc.inline_shapes) != 3 or len(doc.tables) != 8:
        raise ValueError("Missing report structures or tables")
    compact = lambda text: "".join(text.split())
    full_text = compact("".join(page_text))
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if compact(cell.text) not in full_text:
                    raise ValueError(f"Table text missing from PDF: {cell.text}")
    prose = read_json(report/"solar-text.json")
    if "IIH" not in prose["선정 근거"] or "11β-HSD1" not in prose["선정 근거"]:
        raise NarrativeError("Selection narrative must identify the disease and the target")
    route = prose["합성 경로"]
    if re.search(r"(?:ASKCOS|Parrot)(?:의|에서)?\s*(?:역합성\s*)?탐색\s*트리", route):
        raise NarrativeError("Incorrect route-search attribution")
    if re.search(r"(?:중심 후보|CHEMBL4909099)[^.!?]{0,80}(?<!\d)1\s*단계\s*(?:경로가 대표|(?:대표\s*)?경로(?:로|를|다|이다|였다)|로 완결)",route):
        raise NarrativeError("The central candidate has a two-step representative route")
    if "Boc" not in route or not any(term in prose["수율과 한계"] for term in ("미확정", "확정할 수 없", "확정되지 않", "미정")):
        raise NarrativeError("Missing protecting-group interpretation or yield limitation")
    body = " ".join(prose.values())
    # Check each comparison in its own paragraph before accepting a new submission.
    evidence = compact_evidence(report.parent)
    verify_comparisons(prose, evidence)
    if re.search(r"\b(?:true|false|null)\b|(?:herg_risk_flag|low_similarity_flag|selected_model)",body,re.I):
        raise NarrativeError("Internal data representation leaked into the report narrative")
    if re.search(r"(?:결합|도킹)\s*점수[가도는]?[^.]{0,15}높",prose["선정 근거"]):
        raise NarrativeError("Check the direction of the signed docking scores in the selection narrative")
    if re.search(r"CHEMBL3471843(?:을|를|은|는|의)?\s*1\s*단계\s*(?:비교|대표|경로)",body):
        raise NarrativeError("CHEMBL3471843 was incorrectly described as the one-step comparator")
    if re.search(r"(?:두 반응 중|중심 후보의 (?:첫|1)\s*단계)[^.]{0,16}(?:만 포함|와 동일|만 거)",body):
        raise NarrativeError("The one-step comparator has a separate ether-forming reaction")
    for sentence in re.split(r"(?<=[다요])\.|[!?]",prose["수율과 한계"]):
        if "Yield-BERT" in sentence:
            clause = sentence.split("Yield-BERT",1)[1].partition("DRFP")[0]
            if re.search(r"(?:AZ|AstraZeneca)\s*(?:ELN\s*)?(?:시험|분할|데이터)",clause):
                raise NarrativeError("Yield-BERT was attributed to the DRFP benchmark")
    for key in SECTIONS:
        for paragraph in prose[key].split("\n\n"):
            if compact(paragraph) not in full_text:
                raise ValueError(f"Solar paragraph missing from PDF: {key}")
    sources = [report/"evidence.json",report/"structure_check.json",*sorted((report/"figures").glob("*.png")),
               *sorted((report/"tables").glob("*.csv"))]
    dump(report/"verification.json", {
        "pages":len(pages),"docx_tables":len(doc.tables),"docx_figures":len(doc.inline_shapes),
        "solar_sections_verified":list(SECTIONS),
        "artifacts_sha256":{p.relative_to(report).as_posix():sha(p) for p in sources},
        "docx_sha256":sha(report/"final.docx"),"pdf_sha256":sha(report/"final.pdf"),
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", action="store_true",help="Re-render published Solar prose without an API call")
    args = parser.parse_args()
    cache = Path(os.environ["REPORT_TOOLS_DIR"])
    cache.mkdir(parents=True,exist_ok=True)
    runs = ROOT/"runs"
    runs.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
    published = (ROOT/"report/verification.json").is_file()
    replay = args.replay
    key = None
    if not replay:
        prompt = "Personal Upstage API key (hidden)"
        if published:
            prompt += ", or press Enter to reproduce the submission without API use"
        key = (os.environ.get("UPSTAGE_API_KEY") or getpass.getpass(prompt+": ")).strip()
        if not key and not published:
            raise ValueError("A new, source-only project requires an Upstage key.")
        replay = not key
    result = runs/stamp
    with TemporaryDirectory(dir=runs) as stage:
        staged = Path(stage)/"report"
        feedback = None
        for attempt in (1,2):
            with TemporaryDirectory(prefix="hsd1-fresh-") as temp:
                work = Path(temp)
                try:
                    report = build(work,cache,replay,key,feedback)
                except NarrativeError as error:
                    if (work/"report/solar-text.json").is_file():
                        diagnosis = runs/f"incomplete-{stamp}-{attempt}"
                        shutil.copytree(work/"report",diagnosis)
                        print(f"Unverified draft: {diagnosis}",file=sys.stderr)
                    if replay or attempt == 2:
                        raise
                    feedback = str(error)
                    print(f"{error}. Generating once more in an empty workspace.",flush=True)
                    continue
                shutil.copytree(report,staged)
                break
        if not replay and published:
            # Read the released narrative only after the independent report is complete.
            with TemporaryDirectory(prefix="hsd1-submission-") as replay_temp:
                submission = build(Path(replay_temp),cache,True)
                live_metrics = read_json(staged/"verification.json")["artifacts_sha256"]
                if live_metrics != read_json(submission/"verification.json")["artifacts_sha256"]:
                    raise ValueError("Fresh experimental evidence differs from the submission")
                shutil.copytree(submission,staged/"submission")
        staged.replace(result)
    print(f"Report folder: {result}",flush=True)
    if (result/"submission").is_dir():
        print(f"Byte-identical submission: {result/'submission'/'final.pdf'}",flush=True)


if __name__ == "__main__":
    main()
