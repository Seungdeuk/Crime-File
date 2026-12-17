"""스택(백엔드+Caddy)을 임시 폴더에서 띄우고 `browser_check.mjs`(헤드리스 Chrome)를 실행한다.

사용법 (backend/.venv 의 파이썬, Node 와 Chrome 필요):
    python tools/ops/browser_check.py --caddy <caddy.exe> --work <임시 폴더> [--web <프런트 빌드 폴더>]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_stack import REPO, Stack  # noqa: E402

SECONDS = {"r-read": 20, "r-brief": 10, "r-intro": 6, "r-inv1": 60, "r-talk1": 20}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--caddy", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--web", type=Path, default=None)
    a = ap.parse_args()
    scen = a.work / "scenarios"
    shutil.rmtree(scen, ignore_errors=True)
    subprocess.run([sys.executable, str(REPO / "tools" / "synthetic" / "generate.py"), str(scen), "--only", "syn-defense"],
                   check=True, capture_output=True)
    sj = scen / "syn-defense" / "scenario.json"
    d = json.loads(sj.read_text(encoding="utf-8"))
    for r in d["rounds"]:
        r["durationSec"] = SECONDS.get(r["id"], 10)
    sj.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    s = Stack(a.work, a.caddy, web=a.web, backend_port=8244, https_port=8444, scenario_dir=str(scen))
    try:
        s.start()
        p = subprocess.run(["node", str(Path(__file__).with_name("browser_check.mjs")), s.base, "syn-defense",
                            str(a.work / "shots")], env={**os.environ, "NODE_EXTRA_CA_CERTS": str(s.ca_file)},
                           timeout=300)
        return p.returncode
    finally:
        s.stop()


if __name__ == "__main__":
    sys.exit(main())
