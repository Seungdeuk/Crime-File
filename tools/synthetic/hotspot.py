"""평면도·오브젝트 수사(`hotspot`) 합성 4인 시나리오를 만든다 (표준 라이브러리만).

    python tools/synthetic/hotspot.py <새 폴더>/syn-hotspot
    python tools/synthetic/hotspot.py <새 폴더>/syn-puzzle --puzzles   # 퍼즐 2개를 더한 판 (협력형 1개 포함)
    python tools/synthetic/hotspot.py <새 폴더>/syn-coming-soon --announcement   # 제작 예정 카드(announcement.json) 예제

피해자(`victim`)·공개 관계(`victimTie`, `label`)·행적(`timeline.met`)·판 번호(`version`)도 가짜 내용으로 채운다.

`backend/tests/fixtures/scenarios/syn-location` 의 가짜 인물·증거를 가져와 지정한 폴더에 쓴다.
결과물은 커밋하지 않는다(시험과 작성 키트가 만들 때마다 생성한다). 그림은 단색 도형이며 실제 사건·인물·장소가 아니다.
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "backend" / "tests" / "fixtures"
SOURCE = FIXTURES / "scenarios" / "syn-location"

W, H = 960, 720
FLOOR = (214, 208, 196)
WALL = (92, 84, 74)
OBJECT = (150, 132, 108)  # 모든 오브젝트는 같은 색 (색으로 중요도가 드러나지 않게)
LINE = (60, 52, 44)

# 장소: 평면도 영역과 오브젝트 5개 (id, 이름). 위치는 SPOTS 의 순서를 따른다.
MAP = {"atrium": (0.05, 0.08, 0.40, 0.38), "lab": (0.55, 0.08, 0.40, 0.38), "garden": (0.05, 0.54, 0.40, 0.38),
       "vault": (0.55, 0.54, 0.19, 0.38), "roof": (0.76, 0.54, 0.19, 0.38)}
SPOTS = [(0.06, 0.12, 0.24, 0.22), (0.39, 0.08, 0.22, 0.30), (0.70, 0.14, 0.24, 0.24), (0.10, 0.58, 0.30, 0.30), (0.56, 0.60, 0.28, 0.26)]
OBJECTS = {
    "atrium": [("desk", "안내 책상"), ("phone", "휴대전화"), ("shelf", "책꽂이"), ("frame", "액자"), ("umbrella", "우산꽂이")],
    "lab": [("bench", "작업대"), ("cabinet", "보관함"), ("sink", "개수대"), ("monitor", "모니터"), ("bin", "휴지통")],
    "garden": [("bench", "긴 의자"), ("pot", "화분"), ("hose", "물 호스"), ("lamp", "정원등"), ("box", "도구 상자")],
    "vault": [("drawer", "서랍장"), ("crate", "나무 상자"), ("rack", "선반"), ("safe", "작은 금고"), ("ladder", "사다리")],
    "roof": [("tank", "물탱크"), ("chair", "접이식 의자"), ("vent", "환풍구"), ("rail", "난간"), ("bag", "비닐봉지")],
}
# 증거 → 오브젝트. 같은 오브젝트에서 라운드에 따라 다른 증거가 나올 수 있다 (atrium/desk).
EVIDENCE_SPOT = {
    "ev-atrium-note": "desk", "ev-atrium-chat": "phone", "ev-atrium-ledger": "shelf", "ev-atrium-photo": "frame",
    "ev-atrium-update": "desk", "ev-culprit-hint-report": "bench", "ev-smoking-gun": "cabinet", "ev-lab-alibi": "monitor",
    "ev-garden-memo": "pot", "ev-vault-receipt": "drawer", "ev-vault-chat": "crate", "ev-roof-trinket": "vent",
}
NOTES = {("atrium", "umbrella"): "젖지 않은 우산 두 개가 꽂혀 있다.", ("lab", "sink"): "물기가 말라 있다.",
         ("garden", "hose"): "호스는 감긴 채로 놓여 있다."}
ZOOMS = {("garden", "box"): "private/zoom-garden-box.png"}


def png(path: Path, rects: list[tuple[tuple[float, float, float, float], tuple[int, int, int]]],
        size: tuple[int, int] = (W, H), base: tuple[int, int, int] = FLOOR) -> None:
    width, height = size
    rows = [bytearray(bytes(base) * width) for _ in range(height)]
    for (x, y, w, h), color in rects:
        x0, x1 = round(x * width), min(width, round((x + w) * width))
        for row in rows[round(y * height):min(height, round((y + h) * height))]:
            row[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + bytes(r) for r in rows), 9)) + chunk(b"IEND", b""))


def boxed(area: tuple[float, float, float, float], color: tuple[int, int, int], t: float = 0.008):
    x, y, w, h = area
    return [((x, y, w, h), LINE), ((x + t, y + t, w - 2 * t, h - 2 * t), color)]


def room_rects(spots) -> list:
    out = [((0, 0, 1, 0.04), WALL), ((0, 0.46, 1, 0.012), WALL)]
    for i, (x, y, w, h) in enumerate(spots):
        out += boxed((x, y, w, h), OBJECT)
        for n in range(i % 3 + 1):  # 모양만 조금씩 다르게
            out.append(((x + w * 0.15, y + h * (0.2 + 0.25 * n), w * 0.7, h * 0.08), LINE))
    return out


def _record(eid: str, location: str, spot: str, rounds: list[str], title: str, line: str) -> dict:
    return {"id": eid, "title": title, "teaser": "A fake item.", "locationId": location, "hotspotId": spot,
            "availableRounds": rounds, "type": "record", "content": {"heading": title, "lines": [line]}}


def add_puzzles(dest: Path, scenario: dict, variant: dict) -> None:
    """퍼즐 2개: 숫자 규칙(금고, 1차에 발견)과 협력형 글자(도구 상자, 토론에서도 풀기). 단서는 다른 장소에 있다."""
    scenario.update(id="syn-puzzle", episode=902, title="[가짜 시험용] 퍼즐형 증거")
    variant["evidence"] += [
        _record("ev-safe-letter", "vault", "safe", ["r-inv1"], "Safe letter", "REWARDMARK_SAFE a fake letter."),
        _record("ev-box-tape", "garden", "box", ["r-inv1", "r-inv2"], "Box tape", "REWARDMARK_BOX a fake tape."),
        _record("ev-clue-card", "atrium", "umbrella", ["r-inv1", "r-inv2"], "Umbrella card", "CLUEMARK the word is LANTERN."),
    ]
    variant["puzzles"] = [
        {"id": "pz-math", "locationId": "vault", "hotspotId": "safe", "title": "이상한 덧셈",
         "prompt": ["3 + 4 = 712", "4 + 5 = 920", "5 + 6 = 1130", "6 + 7 = ?"], "image": "private/puzzle-math.png",
         "input": {"type": "digits", "length": 4}, "answers": ["1342"],
         "discoverRounds": ["r-inv1"], "solveRounds": ["r-inv1", "r-inv2"],
         "hints": ["HINTMARK_ONE 등호 뒤를 두 덩어리로 나눠 보세요.", "HINTMARK_TWO 앞은 더하기, 뒤는 다른 계산입니다."],
         "rewards": ["ev-safe-letter"], "explanation": ["EXPLAINMARK_MATH 두 수의 합과 곱을 이어 붙입니다."]},
        {"id": "pz-word", "locationId": "garden", "hotspotId": "box", "title": "글자 자물쇠",
         "prompt": ["PROMPTMARK_WORD 상자에 일곱 글자 자물쇠가 있다."], "input": {"type": "text"},
         "answers": ["LANTERN", "ZQALTANSWER"], "discoverRounds": ["r-inv1", "r-inv2"], "discussionAccess": "solve",
         "hints": ["HINTMARK_WORD 입구 쪽을 살펴보세요."], "rewards": ["ev-box-tape"],
         "explanation": ["EXPLAINMARK_WORD 우산꽂이의 카드에 단어가 있습니다."]},
    ]
    png(dest / "assets" / "private" / "puzzle-math.png", boxed((0.1, 0.2, 0.8, 0.6), OBJECT, 0.02), size=(480, 360))
    variant.setdefault("imageAlt", {})["private/puzzle-math.png"] = "네 줄의 식이 적힌 가짜 쪽지."


# 관계도·행적의 가짜 내용 (모든 인물이 같은 칸을 쓴다)
VICTIM = {"name": "가짜 피해자", "intro": "시험용으로 지어낸 사람이다."}
TIES = {"alpha": "시험 모임의 총무", "bravo": "시험 모임의 회원", "charlie": "시험 장소의 관리인", "delta": "시험 모임의 손님"}


def add_relation_map(scenario: dict, variant: dict) -> None:
    scenario["version"] = "1.0"
    scenario["victim"] = VICTIM
    for c in scenario["characters"]:
        if c["id"] in TIES:
            c["victimTie"] = TIES[c["id"]]
    cast = variant["cast"]
    for i, cid in enumerate(cast):
        role = variant["roles"][cid]
        for rel in role["relations"]:
            rel["label"] = "같은 모임" if rel["public"] else "나만 아는 일"
        other = cast[(i + 1) % len(cast)]
        role["timeline"] = [
            {"time": "18:10", "place": "Test Atrium", "text": "가짜 행적: 들어가서 인사를 나눴다.", "met": [other]},
            {"time": "18:40", "place": "Test Lab", "text": "가짜 행적: 혼자 물건을 정리했다."},
        ]


def build_announcement(dest: Path) -> Path:
    """제작 예정 카드 예제. `scenario.json` 이 없는 폴더이며 전부 공개 정보다."""
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit("비어 있지 않은 폴더에는 만들지 않습니다.")
    card = {"id": "syn-coming-soon", "episode": 903, "title": "[가짜 시험용] 제작 예정 카드",
            "publicSynopsis": "PUBLICMARK_SOON 화면 점검에만 쓰는 가짜 소개입니다.", "genres": ["test"],
            "difficulty": "beginner", "estimatedMinutes": {"min": 1, "max": 5}, "supportedPlayers": [4],
            "poster": "public/poster.png"}
    png(dest / "assets" / card["poster"], boxed((0.2, 0.2, 0.6, 0.6), OBJECT, 0.02), size=(480, 640))
    (dest / "announcement.json").write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest


def build(dest: Path, puzzles: bool = False) -> Path:
    scenario = json.loads((SOURCE / "scenario.json").read_text(encoding="utf-8"))
    variant = json.loads((SOURCE / "variants" / "4.json").read_text(encoding="utf-8"))
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit("비어 있지 않은 폴더에는 만들지 않습니다.")
    shutil.copytree(SOURCE / "assets", dest / "assets", ignore=shutil.ignore_patterns("loc-*-detail.png"), dirs_exist_ok=True)

    scenario.update(id="syn-hotspot", episode=901, title="[가짜 시험용] 평면도·오브젝트 수사",
                    supportedPlayers=[4])
    scenario["publicSynopsis"] = "PUBLICMARK_SYNOPSIS 자동 시험에만 쓰는 가짜 사건입니다. 진짜 추리 내용은 없습니다."
    scenario["rules"] = ["수사 라운드마다 장소 2곳을 고를 수 있습니다.", "고른 장소에서 오브젝트를 3개까지 조사합니다.",
                         "찾은 증거는 내 증거함에 담기며, 공개할지는 스스로 정합니다.", "마지막에 비밀 투표를 합니다."]
    scenario["options"]["revealAllEvidenceAfterGame"] = True
    alt = scenario["imageAlt"]
    for key in list(alt):
        if key.startswith("private/loc-"):
            del alt[key]

    for loc in scenario["locations"]:
        lid = loc["id"]
        loc["mapArea"] = dict(zip("xywh", MAP[lid]))
        loc["detailImage"] = f"private/room-{lid}.png"
        spots = []
        for (hid, label), area in zip(OBJECTS[lid], SPOTS):
            spot = {"id": hid, "label": label, **dict(zip("xywh", area))}
            if (lid, hid) in NOTES:
                spot["note"] = NOTES[(lid, hid)]
            if (lid, hid) in ZOOMS:
                spot["zoomImage"] = ZOOMS[(lid, hid)]
                alt[ZOOMS[(lid, hid)]] = "상자 안을 크게 본 가짜 그림"
            spots.append(spot)
        loc["hotspots"] = spots
        png(dest / "assets" / loc["detailImage"], room_rects(SPOTS))
        alt[loc["detailImage"]] = "방 안 그림. " + ", ".join(label for _, label in OBJECTS[lid]) + "이(가) 있다."

    plan = [r for area in MAP.values() for r in boxed(area, (236, 231, 220), 0.006)]
    png(dest / "assets" / "public" / "sitemap.png", plan, base=WALL)
    alt["public/sitemap.png"] = "평면도. 위 왼쪽·위 오른쪽·아래 왼쪽에 큰 방, 아래 오른쪽에 작은 방 두 칸."
    png(dest / "assets" / "private" / "zoom-garden-box.png", boxed((0.2, 0.2, 0.6, 0.6), OBJECT, 0.02), size=(480, 360))
    png(dest / "assets" / "public" / "scene.png", room_rects(SPOTS[:3]))
    alt["public/scene.png"] = "처음 발견된 현장을 나타낸 가짜 그림."

    rounds = scenario["rounds"]
    first = next(i for i, r in enumerate(rounds) if r["type"] == "investigation")
    rounds.insert(first, {"id": "r-scene", "type": "scene", "title": "사건 현장", "mcText": "현장을 살펴보세요.",
                          "durationSec": 20, "advance": {"mode": "all_ready"}, "image": "public/scene.png"})
    for r in rounds:
        if r["type"] == "investigation":
            r["investigation"] = {"mode": "hotspot", "charges": 2, "objectsPerLocation": 3,
                                  "locations": r["investigation"]["locations"]}

    for e in variant["evidence"]:
        e["hotspotId"] = EVIDENCE_SPOT[e["id"]]
    variant["solution"]["evidenceNotes"] = {"ev-atrium-note": {"meaning": "NOTEMARK_ATRIUM 가짜 해설입니다."}}
    add_relation_map(scenario, variant)

    if puzzles:
        add_puzzles(dest, scenario, variant)

    (dest / "variants").mkdir(parents=True, exist_ok=True)
    (dest / "scenario.json").write_text(json.dumps(scenario, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dest / "variants" / "4.json").write_text(json.dumps(variant, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a not in ("--puzzles", "--announcement")]
    if len(args) != 1:
        raise SystemExit(__doc__)
    out = Path(args[0])
    print(build_announcement(out) if "--announcement" in sys.argv else build(out, puzzles="--puzzles" in sys.argv))
