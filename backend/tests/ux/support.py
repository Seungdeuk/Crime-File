"""Phase 7 시험 도구. syn-location 을 임시 폴더에 복사해 역할의 새 선택 필드를 합성 센티널로 채운다."""
import json
import shutil
from pathlib import Path

from tests.investigation.helpers import SYN, make_env, new_game

ROLE_KEYS_P7 = ("summary", "timeline", "heard", "guesses", "unknowns", "answerGuide", "fullScript")


def mark(n: int, cid: str, field: str) -> str:
    return f"ROLEMARK_P7_{n}_{cid}_{field}_END"


def build(tmp_path: Path) -> Path:
    root = tmp_path / "root-ux"
    dest = root / "syn-location"
    shutil.copytree(SYN, dest)
    for n in (4, 5, 6):
        path = dest / "variants" / f"{n}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for cid, role in data["roles"].items():
            role["summary"] = [mark(n, cid, "summary")]
            role["timeline"] = [{"time": "리허설 직후", "place": mark(n, cid, "place"), "text": mark(n, cid, "timeline")}]
            for f in ("heard", "guesses", "unknowns", "fullScript"):
                role[f] = [mark(n, cid, f)]
            role["answerGuide"] = mark(n, cid, "answerGuide")
        data["evidence"][0]["presentation"] = "receipt"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def env(tmp_path: Path, name: str = "p7"):
    root = build(tmp_path)
    app, clock = make_env(tmp_path, root, name)
    return app, clock, root / "syn-location"


def game(client, app, clock, scen_dir: Path, size: int = 5, start: bool = True):
    return new_game(client, app, clock, "syn-location", scen_dir, size, start)
