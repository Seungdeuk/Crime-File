"""합성 시나리오 `syn-location` 헬퍼 (테스트 전용).

실제 본편이 아닌 합성 데이터이다. 센티널 규칙은 scenarios/syn-location/SENTINELS.md 참고.
"""
import json
import re
from pathlib import Path

SYN_DIR = Path(__file__).resolve().parent / "scenarios" / "syn-location"
SECRET_PATTERN = re.compile(r"SENTINEL_[A-Z0-9_]+")
PUBLIC_PATTERN = re.compile(r"PUBLICMARK_[A-Z0-9_]+")

# 어떤 응답·로그·오류에도 (해당 권한 시점 전에는) 나오면 안 되는 식별자 조각
HIDDEN_ID_FRAGMENTS = (
    "ev-smoking-gun", "ev-culprit-hint-report", "culprit-hint", "decisive-photo", "plain-photo",
    "pu-hidden-twist", "pu-final-push", "pu-bravo-extra", "truth.png", "ending-alpha", "ending-bravo",
    "loc-atrium-detail", "loc-lab-detail", "red_herring", "macguffin", "pointsTo", "mandatoryRevealBy", "availableRounds",
)
# 증거 ID 전체 (variants/*.json 의 evidence[].id)
EVIDENCE_IDS = (
    "ev-atrium-note", "ev-atrium-chat", "ev-atrium-ledger", "ev-atrium-photo", "ev-atrium-update",
    "ev-culprit-hint-report", "ev-smoking-gun", "ev-lab-alibi", "ev-garden-memo",
    "ev-vault-receipt", "ev-vault-chat", "ev-roof-trinket",
)
CULPRITS = {4: "charlie", 5: "echo", 6: "foxtrot"}


def collect_sentinels(*, variant: int | None = None) -> set[str]:
    """시나리오 폴더의 JSON 에서 `SENTINEL_*` 문자열을 모두 모은다 (variant 지정 시 그 인원판 + scenario.json)."""
    files = [SYN_DIR / "scenario.json"]
    files += [SYN_DIR / "variants" / f"{variant}.json"] if variant else sorted((SYN_DIR / "variants").glob("*.json"))
    found: set[str] = set()
    for f in files:
        found |= set(SECRET_PATTERN.findall(f.read_text(encoding="utf-8")))
    return found


def load_json(rel: str):
    return json.loads((SYN_DIR / rel).read_text(encoding="utf-8"))


def copy_syn(tmp_path: Path) -> Path:
    """합성 시나리오를 임시 폴더로 복사한다 (폴더 이름 = 시나리오 id)."""
    import shutil

    dst = tmp_path / "syn-location"
    shutil.copytree(SYN_DIR, dst)
    return dst
