"""Windows 터널용 합성 자료를 한 번 준비한다. 기존 폴더는 덮어쓰지 않는다."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def patch(path, change):
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


def multiplayer(scenario):
    scenario["supportedPlayers"] = [4]
    for stage in scenario["rounds"]:
        stage["durationSec"] = 240
        stage["advance"] = {"mode": "timer" if stage["type"] == "vote" else "all_ready"}


def puzzle(scenario):
    for stage in scenario["rounds"]:
        if stage["type"] == "investigation":
            stage["durationSec"] = 300
            break
        stage["durationSec"] = 5


if __name__ == "__main__":
    root = Path(os.environ["LOCALAPPDATA"]) / "CrimeFile" / "QuickTunnel" / "qa" / "scenarios"
    if root.exists():
        sys.exit("합성 폴더가 이미 있습니다. 기존 파일을 유지합니다.")
    target = root / "syn-location"
    shutil.copytree(REPO / "backend/tests/fixtures/scenarios/syn-location", target,
                    ignore=shutil.ignore_patterns("5.json", "6.json"))
    patch(target / "scenario.json", multiplayer)
    patch(target / "variants/4.json", lambda variant: variant.pop("roundPatches", None))
    other = root / "syn-puzzle"
    subprocess.run([sys.executable, "-B", str(REPO / "tools/synthetic/hotspot.py"), str(other), "--puzzles"],
                   cwd=REPO, check=True, stdout=subprocess.DEVNULL)
    patch(other / "scenario.json", puzzle)
    print("터널 검증용 4인 합성 사건 준비 완료")
