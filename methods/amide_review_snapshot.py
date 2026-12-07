"""Rebuild the supplementary report in a new directory from its recorded split results."""
import hashlib
import json
from pathlib import Path
from tempfile import mkdtemp

from amide_review_document import main as render
from amide_review_summary import read, report


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ("summary.json", "split_metrics.csv", "아마이드_후속검증.docx", "아마이드_후속검증.pdf")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rebuild(base, verify=True):
    # The standalone supplement bundles its snapshot in data/. The submission
    # repository records the full study under experiment/amide_holdouts/.
    submission = (base / "reproduce-all.cmd").is_file() or (base / "experiment").is_dir()
    data = base / "experiment/amide_holdouts" if submission else base / "data"
    if not (data / "snapshot.json").is_file():
        raise FileNotFoundError(f"Missing study snapshot: {data / 'snapshot.json'}")
    snapshot = read(data / "snapshot.json")
    plan = snapshot["plan"]
    files = {p.relative_to(data).as_posix(): p for p in data.glob("*/*.json")}
    if {name: digest(path) for name, path in files.items()} != snapshot["inputs"]:
        raise ValueError("Split records differ from the packaged inventory")
    runs = base / "runs"
    runs.mkdir(exist_ok=True)
    output = Path(mkdtemp(prefix="amide-", dir=runs))
    # Summarize exactly the same input bytes checked above, in an isolated run.
    for name, path in files.items():
        dest = output / name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(path.read_bytes())
    summary = report(output, plan, snapshot["state"], snapshot["as_of"])
    if summary["completed"] != snapshot["completed"]:
        raise ValueError("Unexpected number of validated splits")
    if submission and summary["completed"] != summary["planned"]:
        raise ValueError(f"Incomplete submission: {summary['completed']} of {summary['planned']} splits")
    render(output)
    hashes = {name: digest(output / name) for name in OUTPUTS}
    if verify and hashes != read(data / "expected.json"):
        raise ValueError(f"Rebuilt files differ from the reference in {output}")
    return output, hashes


if __name__ == "__main__":
    output, hashes = rebuild(ROOT)
    print(output)
    print(json.dumps(hashes, ensure_ascii=False, indent=2))
