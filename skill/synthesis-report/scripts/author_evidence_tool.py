"""Expose the current run's evidence check to the report author over MCP stdio."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


WORK = Path(__file__).resolve().parents[3]
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
TOOL = {
    "name": "verify",
    "description": "이번 실행의 원자료로 경로·조건·수율 표를 검산하고, 보고서 근거와 SHA-256을 반환한다.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
}


def verify():
    from fresh_report import compact_evidence, dump, sha

    check = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("prepare.py"))],
        cwd=WORK, capture_output=True, timeout=180,
    )
    if check.returncode:
        details = check.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"Evidence verification failed ({check.returncode}): {details[-1200:]}")
    packet = compact_evidence(WORK)
    author = WORK / "author"
    author.mkdir(exist_ok=True)
    output = author / "tool-verified-evidence.json"
    # Publish a complete file only after both reconstruction and validation succeed.
    with TemporaryDirectory(dir=author) as temp:
        staged = Path(temp) / output.name
        dump(staged, packet)
        digest = sha(staged)
        staged.replace(output)
    return {"sha256": digest, "evidence": packet}


def response(message):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    method = message.get("method")
    params = message.get("params", {})
    if not isinstance(params, dict):
        reply["error"] = {"code": -32602, "message": "Expected object parameters"}
    elif method == "initialize":
        version = params.get("protocolVersion")
        reply["result"] = {
            "protocolVersion": version if version in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "serverInfo": {"name": "report-evidence", "version": "1.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": [TOOL]}
    elif method == "tools/call":
        if params.get("name") != "verify" or params.get("arguments", {}) != {}:
            reply["error"] = {"code": -32602, "message": "Expected verify with no arguments"}
        else:
            try:
                text = json.dumps(verify(), ensure_ascii=False)
                result = {"content": [{"type": "text", "text": text}]}
            except Exception as exc:
                result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
            reply["result"] = result
    else:
        reply["error"] = {"code": -32601, "message": "Method not found"}
    return reply


def main():
    for line in sys.stdin.buffer:
        try:
            reply = response(json.loads(line))
        except (UnicodeDecodeError, json.JSONDecodeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        if reply is not None:
            sys.stdout.buffer.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
