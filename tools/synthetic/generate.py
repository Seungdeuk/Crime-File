"""합성 시나리오 생성기 (본편·실제 인물 없음, 내용은 무의미한 시험 문장).

    python tools/synthetic/generate.py <출력폴더> [--timer short|normal|slow] [--only 이름 ...] [--broken] [--no-browser]

만드는 것 (모두 4·5·6인 Variant, 출력 폴더를 그대로 SCENARIO_DIR 로 쓸 수 있다)
    syn-defense   최종 토론 뒤 `r-defense`(최종 변론, discussion 라운드)가 있다. 작은 PNG 몇 장.
    syn-noimage   이미지 필드가 하나도 없다 (assets 폴더 없음). 1차 조사는 evidence 모드, 2차는 location 모드.
    syn-hires     모든 이미지 자리에 2000~4000px JPG/PNG/WebP, 가로·세로·정사각·파노라마 혼합.
    syn-bulk      Variant 당 증거 42개, 장문 개인 대본·개인 정보.
    syn-reveal    필수 증거 0개, 라운드별 전용 증거, 사건 기록, 종료 후 전체 증거·인물 해설 공개.
    broken/<사례>/syn-defense  (--broken) 손상·누락·잘못된 형식·과대 파일. SCENARIO_DIR 로 <출력폴더>를 지정해도 읽히지 않는다.

--timer: short(라운드 5초, 투표 15초, 결과 단계 1초) / normal(기본) / slow(r-brief 5초, 나머지 600초: 수동 UI 점검용)
출력 폴더는 저장소 밖이어야 한다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import images  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
CAST = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]
NAMES = ["합성인물 가온", "합성인물 나래", "합성인물 다솜", "합성인물 라온", "합성인물 마루", "합성인물 바다"]
CULPRIT = {4: "charlie", 5: "echo", 6: "foxtrot"}
SCENARIOS = ("syn-defense", "syn-noimage", "syn-hires", "syn-bulk", "syn-reveal")
BROKEN_CASES = ("missing-file", "case-mismatch", "truncated", "garbage", "zero-byte", "ext-gif", "ext-svg", "oversize")
OVERSIZE_BYTES = 40 * 1024 * 1024

_SENTENCES = (
    "이 문장은 화면 배치를 시험하기 위한 합성 문장이며 실제 사건과 관련이 없다.",
    "저녁 일곱 시 무렵 복도 끝의 시계가 멈춰 있었다고 기억하지만 확신할 수는 없다.",
    "누군가 작업대 위에 파란 상자를 올려 두었고 나중에 다시 보니 위치가 달라져 있었다.",
    "그때 나는 창문을 닫으러 갔다가 아래층에서 의자가 끌리는 소리를 들었다.",
    "다른 사람에게는 말하지 않았지만 열쇠 꾸러미가 평소보다 하나 적었다.",
    "질문을 받으면 먼저 상대의 알리바이를 되묻고 천천히 대답한다.",
)


def prose(seed: int, chars: int) -> str:
    out, n, i = [], 0, seed
    while n < chars:
        s = f"({len(out) + 1}) {_SENTENCES[i % len(_SENTENCES)]}"
        out.append(s)
        n += len(s) + 1
        i += 1
    return " ".join(out)


# ───────────────────────── 라운드 ─────────────────────────


def _durations(timer: str) -> dict[str, int]:
    keys = ("r-read", "r-brief", "r-intro", "r-inv1", "r-talk1", "r-inv2", "r-talk2", "r-defense", "r-vote")
    if timer == "short":
        return {**dict.fromkeys(keys, 5), "r-vote": 15}
    if timer == "slow":
        return {**dict.fromkeys(keys, 600), "r-brief": 5}
    return {"r-read": 120, "r-brief": 60, "r-intro": 180, "r-inv1": 240, "r-talk1": 300, "r-inv2": 240, "r-talk2": 300,
            "r-defense": 180, "r-vote": 90}


def _rounds(profile: str, timer: str, locs: list[str]) -> list[dict]:
    d = _durations(timer)

    def r(rid, rtype, title, mc, mode="timer", **extra):
        return {"id": rid, "type": rtype, "title": title, "mcText": mc, "durationSec": d[rid], "advance": {"mode": mode}, **extra}

    inv1 = {"mode": "location", "charges": 2, "locations": locs}
    inv2 = {"mode": "location", "charges": 2, "locations": locs}
    if profile == "syn-noimage":
        inv1 = {"mode": "evidence", "charges": 2, "locations": locs}
    if profile == "syn-bulk":
        inv1 = {"mode": "location", "charges": 3, "locations": locs}
        inv2 = {"mode": "evidence", "charges": 6, "locations": locs}
    rounds = [
        r("r-read", "role_read", "역할 확인", "[합성] 역할 카드를 확인하세요.", "all_ready"),
        r("r-brief", "briefing", "사건 브리핑", "[합성] 시험용 조각상이 사라졌습니다."),
        r("r-intro", "introduction", "자기소개", "[합성] 돌아가며 소개하세요.", "all_ready"),
        r("r-inv1", "investigation", "1차 조사", "[합성] 1차 조사를 시작합니다.", investigation=inv1),
        r("r-talk1", "discussion", "1차 토론", "[합성] 찾은 것을 비교하세요.", "all_ready"),
        r("r-inv2", "investigation", "2차 조사", "[합성] 2차 조사를 시작합니다.", "all_ready", investigation=inv2),
        r("r-talk2", "discussion", "최종 토론", "[합성] 마지막 토론입니다.", "all_ready"),
    ]
    if profile == "syn-defense":
        rounds.append(r("r-defense", "discussion", "최종 변론",
                        "[합성] 한 사람씩 최종 변론을 하세요. 변론 중에는 끼어들지 않습니다.", "all_ready"))
    rounds.append(r("r-vote", "vote", "비밀 투표", "[합성] 범인을 지목하세요."))
    return rounds


# ───────────────────────── 이미지 계획 ─────────────────────────


class Images:
    """선언된 이미지(경로 → 크기)를 모아 마지막에 한 번에 만든다."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[int, int]] = {}
        self.alt: dict[str, str] = {}

    def add(self, rel: str, w: int, h: int) -> str:
        self.files.setdefault(rel, (w, h))
        self.alt.setdefault(rel, f"[합성] 자리 그림 {len(self.files)}번 {w}x{h}")  # 파일 이름은 넣지 않는다 (응답에 나가므로)
        return rel

    def write(self, root: Path, browser: str | None) -> None:
        jobs = []
        for n, (rel, (w, h)) in enumerate(self.files.items(), start=1):
            path = root / "assets" / rel
            if path.suffix == ".png":
                images.write_png(path, w, h, n)
            elif browser:
                jobs.append((path, w, h, n))
            else:
                raise RuntimeError("JPG/WebP 를 만들 브라우저가 없습니다 (--no-browser 는 PNG 만 씁니다).")
        if jobs:
            images.write_with_browser(jobs, browser)


def _image_plan(profile: str, locs: list[str], png_only: bool) -> tuple[Images, dict]:
    """이미지 자리 → 경로. 반환: (Images, slots)."""
    im = Images()
    s: dict = {"scenario": {}, "locPreview": {}, "locDetail": {}, "portrait": {}, "round": {}, "evidence": [], "pu": None,
               "truth": None, "ending": {}}
    if profile == "syn-defense":
        s["scenario"]["poster"] = im.add("public/poster.png", 600, 800)
        s["scenario"]["briefingImage"] = im.add("public/briefing.png", 800, 450)
        s["locDetail"][locs[0]] = im.add("private/detail-hall.png", 800, 600)
        s["round"]["r-defense"] = im.add("public/round-defense.png", 800, 450)
        s["evidence"] = [im.add("private/photo-01.png", 640, 480)]
        s["truth"] = im.add("private/truth.png", 800, 450)
        return im, s
    if profile == "syn-reveal":
        s["evidence"] = [im.add(f"private/photo-{i:02d}.png", 640, 480) for i in (1, 2, 3)]
        return im, s
    if profile != "syn-hires":
        return im, s

    def add(stem: str, ext: str, w: int, h: int) -> str:
        return im.add(f"{stem}.{'png' if png_only else ext}", w, h)

    s["scenario"] = {
        "poster": add("public/poster", "jpg", 2000, 3000),
        "victimPortrait": add("public/victim", "webp", 2000, 2500),
        "briefingImage": add("public/briefing", "jpg", 3840, 2160),
        "siteMap": add("public/sitemap", "png", 4000, 3000),
    }
    s["round"] = {"r-brief": add("public/round-brief", "webp", 4000, 1700), "r-talk2": add("public/round-final", "jpg", 2160, 3840)}
    prev = [("jpg", 3000, 2000), ("webp", 2000, 3000), ("png", 2048, 2048), ("jpg", 4000, 2250)]
    det = [("jpg", 4000, 3000), ("webp", 2250, 4000), ("png", 3000, 2000), ("jpg", 3000, 3000)]
    for lid, (e1, w1, h1), (e2, w2, h2) in zip(locs, prev, det):
        s["locPreview"][lid] = add(f"public/loc-{lid}", e1, w1, h1)
        s["locDetail"][lid] = add(f"private/detail-{lid}", e2, w2, h2)
    por = [("jpg", 2000, 2000), ("webp", 2000, 2667), ("png", 2000, 2000), ("jpg", 2400, 3000), ("webp", 2048, 2048),
           ("jpg", 3000, 2000)]
    for cid, (e, w, h) in zip(CAST, por):
        s["portrait"][cid] = add(f"public/portrait-{cid}", e, w, h)
    ev = [("jpg", 4032, 3024), ("png", 2480, 3508), ("webp", 3024, 4032), ("jpg", 4000, 1500), ("webp", 3000, 3000),
          ("png", 4000, 3000)]
    s["evidence"] = [add(f"private/photo-{i:02d}", e, w, h) for i, (e, w, h) in enumerate(ev, start=1)]
    s["pu"] = add("private/memory", "webp", 3000, 2000)
    s["truth"] = add("private/truth", "jpg", 4000, 2250)
    end = [("jpg", 2000, 3000), ("webp", 3000, 2000), ("png", 2000, 2000), ("jpg", 2400, 3200), ("webp", 3200, 2400),
           ("jpg", 4000, 2000)]
    for cid, (e, w, h) in zip(CAST, end):
        s["ending"][cid] = add(f"private/ending-{cid}", e, w, h)
    return im, s


# ───────────────────────── 본문 ─────────────────────────


def _locations(profile: str) -> list[str]:
    base = ["hall", "studio", "yard", "storage"]
    return base + ["attic", "office", "dock"] if profile == "syn-bulk" else base


def _evidence(profile: str, n: int, locs: list[str], cast: list[str], slots: dict) -> list[dict]:
    count = 42 if profile == "syn-bulk" else 14
    long = profile == "syn-bulk"
    culprit = CULPRIT[n]
    photos = list(slots["evidence"])
    out = []
    nl = len(locs)
    for k in range(count):
        loc = locs[k % nl]
        rnd = "r-inv1" if (k // nl) % 2 == 0 else "r-inv2"
        eid = f"evx-v{n}-{k + 1:02d}"
        mark = f"SENTINEL_EV_V{n}_{k + 1:02d}"
        ev = {"id": eid, "title": f"[합성] 자료 {n}-{k + 1:02d}", "teaser": f"합성 힌트 {k + 1}", "locationId": loc,
              "availableRounds": [rnd],
              "tags": {"pointsTo": [culprit] if k % 7 == 0 else [], "kind": "decisive" if k == 0 else "narrative"}}
        kind = ("text", "chat", "record")[k % 3]
        if photos and k % 2 == 1:  # 1, 3, 5 ... 번째를 이미지 증거로
            ev["type"] = "image"
            ev["content"] = {"asset": photos.pop(0), "caption": f"{mark} 합성 사진 설명", "transcript": f"{mark} 판독 텍스트 {k + 1}"}
        elif kind == "text":
            paras = [f"{mark} {prose(k, 700 if long else 60)}"]
            paras += [prose(k + j, 600) for j in range(1, 4)] if long else []
            ev["type"], ev["content"] = "text", {"paragraphs": paras}
        elif kind == "chat":
            msgs = [{"from": "가" if j % 2 == 0 else "나", "text": f"{mark} 합성 대화 {j + 1}", "time": f"19:{j:02d}"}
                    for j in range(24 if long else 3)]
            ev["type"], ev["content"] = "chat", {"participants": ["가", "나"], "messages": msgs}
        else:
            lines = [f"{mark} 합성 기록 {j + 1:02d} · 항목 · 수량 1" for j in range(30 if long else 4)]
            ev["type"], ev["content"] = "record", {"heading": "[합성] 출입 기록", "lines": lines}
        out.append(ev)
    # 필수 증거 2개: 1차 토론과 최종 토론이 끝날 때 자동 공개
    for k, by in (() if profile == "syn-reveal" else ((2, "r-talk1"), (nl + 3, "r-talk2"))):
        out[k]["mandatory"], out[k]["mandatoryRevealBy"] = True, by
    return out


def _role(profile: str, n: int, i: int, cast: list[str], slots: dict) -> dict:
    cid = cast[i]
    up = cid.upper()
    long = profile == "syn-bulk"

    def t(tag: str, size: int, seed: int = 0) -> str:
        return f"SENTINEL_{tag}_V{n}_{up} " + prose(i * 11 + seed, size if long else 30)

    relations = [{"to": o, "text": t("REL", 300, j), "public": False} for j, o in enumerate(cast) if o != cid]
    relations[0]["public"] = True
    relations[0]["text"] = f"[합성] 공개 관계: {cid} 와 {relations[0]['to']} 는 같은 동아리다."
    updates = []
    rounds = ["r-talk1", "r-inv2"] + (["r-defense"] if profile == "syn-defense" else ["r-talk2"])
    if long:
        rounds = ["r-brief", "r-inv1", "r-talk1", "r-inv2", "r-talk2"]
    for j, rid in enumerate(rounds):
        u = {"id": f"pux-{cid}-{j + 1}", "visibleFromRound": rid, "title": f"[합성] 추가 정보 {j + 1}", "body": t("PU", 1500, j)}
        if slots["pu"] and j == 0:
            u["image"] = slots["pu"]
        updates.append(u)
    role = {
        "relationToVictim": t("ROLE", 600, 1),
        "relations": relations,
        "whereabouts": t("ROLE", 3000, 2),
        "knownFacts": [t("ROLE", 300, j) for j in range(12 if long else 2)],
        "secrets": [t("SECRET", 300, j) for j in range(6 if long else 1)],
        "goal": t("ROLE", 500, 3),
        "actingNotes": t("ROLE", 1500, 4),
        "isCulprit": cid == CULPRIT[n],
        "privateUpdates": updates,
    }
    if role["isCulprit"]:
        role["culpritBrief"] = f"SENTINEL_CULPRITBRIEF_V{n} " + prose(99, 2000 if long else 30)
    return role


def build_documents(profile: str, timer: str, png_only: bool = False) -> tuple[dict, dict[int, dict], Images]:
    locs = _locations(profile)
    im, slots = _image_plan(profile, locs, png_only)
    chars = []
    for cid, name in zip(CAST, NAMES):
        c = {"id": cid, "name": name, "age": 20 + len(cid), "job": "합성 직업", "persona": "시험용 말투",
             "publicBio": f"PUBLICMARK_BIO_{cid.upper()} " + prose(len(cid), 700 if profile == "syn-bulk" else 40)}
        if cid in slots["portrait"]:
            c["portrait"] = slots["portrait"][cid]
        chars.append(c)
    locations = []
    for lid in locs:
        loc = {"id": lid, "name": f"합성 장소 {lid}", "description": f"[합성] {lid} 설명"}
        if lid in slots["locPreview"]:
            loc["image"] = slots["locPreview"][lid]
        if lid in slots["locDetail"]:
            loc["detailImage"] = slots["locDetail"][lid]
        locations.append(loc)
    rounds = _rounds(profile, timer, locs)
    for r in rounds:
        if r["id"] in slots["round"]:
            r["image"] = slots["round"][r["id"]]
    short = timer == "short"
    scenario = {
        "schemaVersion": 1, "id": profile, "episode": 910 + SCENARIOS.index(profile), "title": f"[합성] {profile}",
        "publicSynopsis": "[합성] 자동 시험과 화면 점검에만 쓰는 가짜 시나리오입니다. 실제 사건이 아닙니다.",
        "genres": ["test"], "difficulty": "beginner", "estimatedMinutes": {"min": 1, "max": 60},
        "supportedPlayers": [4, 5, 6], "rules": ["[합성] 시험용 규칙입니다."],
        "options": {"revealVoters": True, "revoteDiscussionSec": 10 if short else 60, "revoteSec": 15 if short else 60,
                    "revealStepSec": 1 if short else 5},
        "locations": locations, "characters": chars, "rounds": rounds, **slots["scenario"],
    }
    if profile == "syn-reveal":
        scenario["options"]["revealAllEvidenceAfterGame"] = True
        scenario["caseRecords"] = [{"id": "rec-first", "title": "[합성] 기본 감식 결과", "paragraphs": ["[합성] 사망 추정 시각은 시험값입니다."]}]
    scen_paths = [v for v in slots["scenario"].values()]
    for group in ("locPreview", "locDetail", "portrait", "round"):
        scen_paths += list(slots[group].values())
    if scen_paths:
        scenario["imageAlt"] = {p: im.alt[p] for p in scen_paths}

    variants = {}
    for n in (4, 5, 6):
        cast = CAST[:n]
        evidence = _evidence(profile, n, locs, cast, slots)
        culprit = CULPRIT[n]
        solution = {
            "culpritId": culprit,
            "motive": f"SENTINEL_MOTIVE_V{n} 합성 동기",
            "truth": [f"SENTINEL_TRUTH_V{n}_{k} " + prose(k, 600 if profile == "syn-bulk" else 30) for k in range(3)],
            "timeline": [{"time": f"19:0{k}", "text": f"SENTINEL_TIMELINE_V{n}_{k}"} for k in range(4)],
            "keyEvidence": [{"evidenceId": evidence[k]["id"], "explanation": f"SENTINEL_KEYEXPL_V{n}_{k}"} for k in (0, 2)],
            "endings": {c: f"SENTINEL_ENDING_V{n}_{c.upper()} 합성 후일담" for c in cast},
        }
        paths = [e["content"]["asset"] for e in evidence if e["type"] == "image"]
        if slots["truth"]:
            solution["truthImage"] = slots["truth"]
            paths.append(slots["truth"])
        if slots["ending"]:
            solution["endingImages"] = {c: slots["ending"][c] for c in cast}
            paths += list(solution["endingImages"].values())
        if slots["pu"]:
            paths.append(slots["pu"])
        v = {"players": n, "cast": cast, "roles": {c: _role(profile, n, i, cast, slots) for i, c in enumerate(cast)},
             "evidence": evidence, "solution": solution}
        if profile == "syn-reveal":  # 센티널 접두사 KEYEXPL/ENDING 은 "FINISHED 에서만" 검사에 걸린다
            ids = [e["id"] for e in evidence]
            solution["evidenceNotes"] = {
                eid: {"meaning": f"SENTINEL_KEYEXPL_V{n}_NOTE_{k:02d} 합성 의미", "links": [ids[(k + 1) % len(ids)]],
                      "category": ("decisive", "connective", "alibi", "red_herring")[k % 4]}
                for k, eid in enumerate(ids)}
            solution["characterReveals"] = {
                c: {"secrets": [f"SENTINEL_ENDING_V{n}_REVEAL_{c.upper()} 합성 비밀"], "motive": "[합성] 실제 동기",
                    "relationships": ["[합성] 숨겨진 관계"], "notes": ["[합성] 사건 해설"]} for c in cast}
            v["caseRecords"] = [{"id": "rec-late", "title": f"[합성] {n}인 2차 감식", "paragraphs": ["[합성] 2차 감식 결과"],
                                 "visibleFromRound": "r-inv2"}]
        if paths:
            v["imageAlt"] = {p: im.alt[p] for p in paths}
        variants[n] = v
    return scenario, variants, im


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def build_one(out: Path, profile: str, timer: str, browser: str | None) -> Path:
    root = out / profile
    shutil.rmtree(root, ignore_errors=True)
    scenario, variants, im = build_documents(profile, timer, png_only=browser is None)
    _write_json(root / "scenario.json", scenario)
    for n, v in variants.items():
        _write_json(root / "variants" / f"{n}.json", v)
    im.write(root, browser)
    return root


def build_broken(out: Path, timer: str) -> dict[str, Path]:
    """syn-defense 를 바탕으로 한 결함 사례. 사례마다 `broken/<사례>/syn-defense` (증거 사진 private/photo-01.png 를 바꾼다)."""
    base = out / "broken"
    shutil.rmtree(base, ignore_errors=True)
    src = build_one(base / "_base", "syn-defense", timer, None)
    made: dict[str, Path] = {}
    for case in BROKEN_CASES:
        dst = base / case / "syn-defense"
        shutil.copytree(src, dst)
        photo = dst / "assets" / "private" / "photo-01.png"
        if case == "missing-file":
            photo.unlink()
        elif case == "case-mismatch":
            tmp = photo.with_name("tmp.bin")
            photo.rename(tmp)
            tmp.rename(photo.with_name("Photo-01.png"))
        elif case == "truncated":
            data = photo.read_bytes()
            photo.write_bytes(data[: len(data) // 3])
        elif case == "garbage":
            photo.write_bytes(b"<html><script>alert(1)</script>this is not an image")
        elif case == "zero-byte":
            photo.write_bytes(b"")
        elif case == "oversize":
            with open(photo, "ab") as f:
                f.write(b"\0" * OVERSIZE_BYTES)
        else:  # 지원하지 않는 확장자를 참조
            ext = case.split("-")[1]
            photo.rename(photo.with_suffix("." + ext))
            for vf in (dst / "variants").glob("*.json"):
                vf.write_text(vf.read_text(encoding="utf-8").replace("private/photo-01.png", f"private/photo-01.{ext}"),
                              encoding="utf-8")
        made[case] = dst
    shutil.rmtree(base / "_base")
    return made


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="CRIME FILE 합성 시나리오 생성기")
    ap.add_argument("out", help="출력 폴더 (저장소 밖)")
    ap.add_argument("--timer", choices=("short", "normal", "slow"), default="normal", help="라운드 시간 (기본 normal)")
    ap.add_argument("--short", action="store_const", const="short", dest="timer", help="--timer short 와 같음")
    ap.add_argument("--only", nargs="+", choices=SCENARIOS, help="일부 시나리오만")
    ap.add_argument("--broken", action="store_true", help="결함 사례(broken/)도 만든다 (약 40MB 추가)")
    ap.add_argument("--no-browser", action="store_true", help="브라우저 없이 PNG 만 (JPG/WebP 자리도 PNG)")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    if out == REPO or REPO in out.parents:
        print("출력 폴더는 저장소 밖이어야 합니다.", file=sys.stderr)
        return 2
    browser = None if args.no_browser else images.find_browser()
    wanted = args.only or SCENARIOS
    if browser is None and "syn-hires" in wanted and not args.no_browser:
        print("Chrome/Edge 를 찾지 못했습니다. CHROME_PATH 를 지정하거나 --no-browser 를 쓰세요.", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    for name in wanted:
        root = build_one(out, name, args.timer, browser)
        files = [f for f in (root / "assets").rglob("*") if f.is_file()] if (root / "assets").is_dir() else []
        print(f"{name}: 이미지 {len(files)}개, {sum(f.stat().st_size for f in files) / 1048576:.1f} MiB")
    if args.broken:
        print(f"broken: {', '.join(build_broken(out, args.timer))}")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
