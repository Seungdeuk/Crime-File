"""pytest JUnit XML 과 vitest JSON 을 읽어 하나의 요약(JSON)으로 집계한다.

사용: python tools/test_report.py --junit reports/phase5/backend.xml \
          --vitest reports/phase5/frontend.json --out reports/phase5/summary.json
실패·오류가 있거나 입력이 비어 있으면 종료 코드 1.
"""
import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def read_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    out = {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "xfail": 0,
           "durationSec": 0.0, "skippedTests": [], "failedTests": []}
    for suite in suites:
        out["durationSec"] += float(suite.get("time", 0) or 0)
        for case in suite.findall("testcase"):
            name = f"{case.get('classname', '')}::{case.get('name', '')}"
            out["total"] += 1
            if case.find("failure") is not None:
                out["failed"] += 1
                out["failedTests"].append(name)
            elif case.find("error") is not None:
                out["errors"] += 1
                out["failedTests"].append(name)
            elif (skip := case.find("skipped")) is not None:
                if skip.get("type") == "pytest.xfail":
                    out["xfail"] += 1
                else:
                    out["skipped"] += 1
                    out["skippedTests"].append({"test": name, "reason": skip.get("message", "")})
            else:
                out["passed"] += 1
    out["durationSec"] = round(out["durationSec"], 1)
    return out


def read_vitest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"files": len(data.get("testResults", [])), "total": data["numTotalTests"],
            "passed": data["numPassedTests"], "failed": data["numFailedTests"],
            "skipped": data.get("numPendingTests", 0) + data.get("numTodoTests", 0),
            "success": bool(data.get("success"))}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--junit", type=Path, required=True)
    ap.add_argument("--vitest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    backend = read_junit(args.junit)
    frontend = read_vitest(args.vitest)
    ok = (backend["total"] > 0 and frontend["total"] > 0 and not backend["failed"]
          and not backend["errors"] and not frontend["failed"] and frontend["success"])
    summary = {"ok": ok, "commit": git("rev-parse", "HEAD"),
               "workingTreeDirty": bool(git("status", "--porcelain", "--untracked-files=no")),
               "backend": backend, "frontend": frontend}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": ok, "backend": {k: backend[k] for k in ("total", "passed", "failed", "errors", "skipped", "xfail")},
                      "frontend": frontend}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
