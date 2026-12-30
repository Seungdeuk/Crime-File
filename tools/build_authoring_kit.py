"""시나리오 작성 키트(`scenario-authoring-kit.zip`)를 만든다.

사용법 (저장소 어디서든):
    python tools/build_authoring_kit.py                 # 저장소 루트에 scenario-authoring-kit.zip 생성
    python tools/build_authoring_kit.py --output 경로.zip
    python tools/build_authoring_kit.py --list          # 들어갈 파일 목록만 출력

키트에는 최신 JSON Schema 2종, SCENARIO_GUIDE.md, SCHEMA_CHANGELOG.md, 등록·검증 안내, 공개 예제(EP.00)와
합성 예제(location·평면도·퍼즐·제작 예정 카드)만 들어간다. 본편·비공개 시나리오·환경 변수·절대 경로는 들어가지 않으며 만들기 전에 검사한다.
ZIP 은 `.gitignore`(`*.zip`)로 추적되지 않는 산출물이다. **커밋하지 말 것.**
스키마·가이드는 docs/ 파일이 아니라 모델(backend/app/scenario/models.py)에서 바로 생성한 최신 내용을 쓴다.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
DEFAULT_OUTPUT = REPO / "scenario-authoring-kit.zip"
ZIP_DATE = (2026, 1, 1, 0, 0, 0)  # 재현 가능한 ZIP (같은 입력 → 같은 바이트)

EP00_DIR = BACKEND / "scenarios" / "ep00-lost-trophy"
SYN_DIR = BACKEND / "tests" / "fixtures" / "scenarios" / "syn-location"
HOT_GENERATOR = REPO / "tools" / "synthetic" / "hotspot.py"  # 이 예제는 커밋하지 않고 만들 때 생성한다
# 예제로 허용하는 시나리오 ID 와 그 폴더 (여기에 없는 시나리오는 키트에 넣지 않는다)
EXAMPLES = {"ep00-lost-trophy": EP00_DIR, "syn-location": SYN_DIR, "syn-hotspot": None, "syn-puzzle": None}
ANNOUNCEMENT_EXAMPLE = "syn-coming-soon"  # 제작 예정 카드 예제 (scenario.json 이 없는 폴더, 만들 때 생성)
EXAMPLE_EXCLUDE = {"SENTINELS.md"}  # 테스트 전용 문서
TEXT_SUFFIXES = {".json", ".md", ".txt"}

REGISTER_AND_VALIDATE = """# 시나리오 등록과 검증 (REGISTER_AND_VALIDATE)

이 키트는 CRIME FILE 시나리오를 만들고 검증하는 데 필요한 규격과 예제를 담고 있습니다.

## 키트 구성
| 파일 | 설명 |
|---|---|
| `scenario.schema.json`, `variant.schema.json` | `scenario.json` / `variants/<인원>.json` 의 JSON Schema |
| `SCENARIO_GUIDE.md` | 첫 대사와 공개 행적, 개인 행동 지침 및 범인 전용 방어 지침 작성법과 신규 기본 도입부(시간 제한 없는 브리핑 → 역할 숙지 → 자유 대화 → 조사)와 작성 규격서 (규칙, 조사 방식, 역할 카드·관계도, 이미지 규칙, 퍼즐, 설계 기준, 필드 레퍼런스) |
| `SCHEMA_CHANGELOG.md` | 스키마·검증기·해시 변경 이력 |
| `examples/ep00-lost-trophy/` | 공개 예제 (evidence 모드, 4/5/6인) |
| `examples/syn-location/` | 합성 예제 (location 모드, 모든 이미지 필드, 증거 태그). 내용은 가짜이며 검증기가 내는 경고 일부는 의도된 것 |
| `examples/syn-hotspot/` | 합성 4인 예제 (평면도·오브젝트 수사 `hotspot`, 사건 현장 라운드, 확대 그림, 종료 후 공개, 피해자·관계도·행적 `met`) |
| `examples/syn-puzzle/` | 합성 4인 예제 (`syn-hotspot` + 퍼즐 2개. 협력형 1개 포함). 잠금 전 기록 `previewEvidenceId`는 선택 사항. 작성법은 가이드 §6.10 |
| `examples/syn-coming-soon/` | 제작 예정 카드(`announcement.json`) 예제. 가이드 §2.1 |
| `hotspot_picker.html` | 그림 위를 드래그해 좌표를 뽑는 도구 (브라우저로 열기, 오프라인) |

## 1. 시나리오 폴더 만들기
```
<시나리오 id>/
├─ scenario.json
├─ variants/4.json, 5.json, 6.json      (supportedPlayers 와 정확히 일치)
└─ assets/public/ , assets/private/
```
예제 폴더를 복사해 고치는 것이 가장 쉽습니다. 새 시나리오는 조사 라운드마다 `"mode"`(`hotspot` 또는 `location`)를 명시하세요.
아직 만들지 않은 에피소드는 `<id>/announcement.json` 만 두면 "제작 예정" 카드로 보입니다. 에피소드 번호 `0` 은 개발용이라 목록에 숨고, `SHOW_DEV_EPISODES=1` 로 켭니다.
JSON 파일에 `"$schema"` 키를 넣지 마세요 (알 수 없는 키로 거부됩니다). 편집기에서는 스키마 파일을 파일 패턴에 연결하세요.

## 2. 어디에 두나 (중요)
- **실제(본편) 시나리오는 공개 저장소에 커밋하지 않습니다.** 저장소 루트의 `private_scenarios/<id>/` (Git·Docker 무시 대상) 또는 저장소 밖 폴더에 두고 `SCENARIO_DIR` 환경 변수로 가리킵니다.
  - `SCENARIO_DIR=경로1;경로2` (Windows 는 `;`, 그 외는 `:`)
- `backend/scenarios/` 에는 공개 예제만 둡니다. 본편을 거기에 넣지 마세요.
- 이 키트(ZIP)도 커밋하지 않습니다.
- 커밋 전에 `python tools/check_repo_hygiene.py` 로 비공개 파일이 추적되지 않는지 확인하세요.

## 3. 검증
저장소의 `backend` 폴더에서 실행합니다.
```
python -m app.scenario.validate ../private_scenarios/<id>      # 시나리오 폴더 하나
python -m app.scenario.validate ../private_scenarios            # 하위 시나리오 전부
python -m app.scenario.validate <경로> --info                   # 정보(info) 권장 사항까지
python -m app.scenario.validate <경로> --json --no-assets       # 기계 판독 출력, 이미지 존재 검사 생략
```
종료 코드: `0` 오류 없음, `1` 오류 있음, `2` 검증할 시나리오 없음. 출력에는 ID·경로만 나오고 본문(정답·비밀)은 나오지 않습니다.
서버는 시작할 때 같은 검증을 하며, 오류가 있는 시나리오는 로드되지 않습니다.

## 4. 경고와 정보의 뜻
**오류**는 반드시 고쳐야 합니다 (형식, 참조 무결성, 이미지 폴더·경로, `imageAlt` 키 등). **경고**는 로딩을 막지 않지만 확인하세요.

| 코드 | 뜻 |
|---|---|
| `LINT_NO_CULPRIT_EVIDENCE` / `LINT_FEW_CULPRIT_EVIDENCE` | `tags.pointsTo` 로 범인을 가리키는 증거가 없거나 1개뿐 |
| `LINT_NO_MANDATORY_EVIDENCE` | 필수(자동 공개) 증거가 없음 |
| `LINT_LONG_TEXT` | 800자 넘는 텍스트 (모바일에서 읽기 어려움) |
| `LINT_ID_HINT` | 증거 ID·이미지 파일명에 정답을 암시하는 단어 (`culprit`, `decisive` 등) |
| `LINT_MANDATORY_RED_HERRING` | 필수 증거가 `red_herring` 으로 분류됨 |
| `LOCATION_CHARGES_EXCEED_LOCATIONS` | location 모드 `charges` 가 그 라운드 장소 수보다 큼 |
| `LOCATION_NO_EVIDENCE` | location 모드 라운드의 장소에 그 라운드 증거가 하나도 없음 (고르면 횟수만 소모) |
| `LINT_VICTIM_TIE_PARTIAL` / `LINT_PUBLIC_RELATION_UNEVEN` / `LINT_RELATION_LABEL_PARTIAL` | 관계도에서 일부 인물만 눈에 띔 (`victimTie`·공개 관계·`label` 편중) |
| `LINT_DIR_NAME` | 폴더 이름과 시나리오 `id` 가 다름 |
| `PUZZLE_SHORT_ANSWER` / `PUZZLE_ANSWER_IN_TEXT` | 네 자리 미만 숫자 정답 / 정답이 문제·힌트에 그대로 있음 |
| `PUZZLE_TOO_MANY` / `PUZZLE_HIDES_KEY_EVIDENCE` | 퍼즐 3개 초과 / 핵심 증거가 퍼즐 뒤에만 있음 |

**정보(info)** 는 `--info` 로만 표시되며 권장 사항입니다: `IMAGE_NO_ALT`(대체 텍스트 없음), `IMAGE_NO_TRANSCRIPT`(이미지 증거에 판독 텍스트 없음), `LINT_KIND_PARTIAL`(증거 `tags.kind` 가 일부에만 있음), `LINT_NO_DECISIVE`(`decisive` 증거 없음).
`tags.kind` 는 제작 보조용이며 엔진은 분류나 비율을 강제하지 않습니다.

검증기는 **구조만** 확인합니다. 추리가 말이 되는지는 사람이 플레이 테스트로 확인하세요.

## 5. 이미지 공개 범위 요약
`public/` 은 게임 시작 후 모든 참가자에게 보입니다 (포스터, 피해자·브리핑·배치도, 장소 미리보기, 라운드 이미지, 인물). 단, 포스터는 게임 전에 시나리오 목록에도 보입니다. `private/` 은 접근 조건을 만족한 사람만 봅니다 (장소 상세, 증거, 개인 정보, 진상·엔딩). 미리보기·배치도에 단서를 넣지 마세요. 자세한 표는 `SCENARIO_GUIDE.md` 6.2 를 보세요.
"""

# 키트에 넣으면 안 되는 내용 (파일 이름과 본문 모두 검사). 본문 검사는 텍스트 파일만 한다.
FORBIDDEN_NAME_PARTS = ("private_scenarios", "scenarios_private", ".env", ".git", "__pycache__", ".db", ".sqlite", ".pem", ".key")
FORBIDDEN_TEXT_PATTERNS = [
    re.compile(r"[A-Za-z]:\\"),                       # Windows 절대 경로
    re.compile(r"/(Users|home)/[A-Za-z0-9_.-]+/"),    # 유닉스 홈 경로
    re.compile(r"SERVER_SECRET\s*="),                 # 환경 변수 값
    re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{16,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def _generated() -> dict[str, bytes]:
    """스키마와 가이드를 모델에서 생성한 최신 내용으로 가져온다 (docs/ 의 파일이 오래되었어도 영향 없음)."""
    sys.path.insert(0, str(BACKEND))
    from app.scenario.schema import DOCS, build_outputs  # noqa: PLC0415

    outputs = {p.name: c for p, c in build_outputs().items()}
    for name in ("scenario.schema.json", "variant.schema.json", "SCENARIO_GUIDE.md"):
        if name not in outputs:
            raise SystemExit(f"{name} 을(를) 생성하지 못했습니다 ({DOCS})")
    return {name: outputs[name].replace("\r\n", "\n").encode("utf-8") for name in ("scenario.schema.json", "variant.schema.json", "SCENARIO_GUIDE.md")}


def _example_files(root: Path, prefix: str) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.name in EXAMPLE_EXCLUDE or "__pycache__" in f.parts:
            continue
        data = f.read_bytes()
        if f.suffix in TEXT_SUFFIXES:
            data = data.replace(b"\r\n", b"\n")
        out[f"{prefix}/{f.relative_to(root).as_posix()}"] = data
    return out


def _hotspot_module():
    spec = importlib.util.spec_from_file_location("synhot", HOT_GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_entries() -> dict[str, bytes]:
    """ZIP 안 경로 → 바이트. 정렬된 순서로 반환한다."""
    entries: dict[str, bytes] = {}
    gen = _generated()
    entries["scenario.schema.json"] = gen["scenario.schema.json"]
    entries["variant.schema.json"] = gen["variant.schema.json"]
    entries["SCENARIO_GUIDE.md"] = gen["SCENARIO_GUIDE.md"]
    entries["SCHEMA_CHANGELOG.md"] = (REPO / "docs" / "SCHEMA_CHANGELOG.md").read_bytes().replace(b"\r\n", b"\n")
    entries["REGISTER_AND_VALIDATE.md"] = REGISTER_AND_VALIDATE.encode("utf-8")
    entries["hotspot_picker.html"] = (REPO / "tools" / "hotspot_picker.html").read_bytes().replace(b"\r\n", b"\n")
    with tempfile.TemporaryDirectory(prefix="cf-kit-") as tmp:
        for sid, root in EXAMPLES.items():
            if root is None:
                root = _hotspot_module().build(Path(tmp) / sid, puzzles=sid == "syn-puzzle")
            if not (root / "scenario.json").is_file():
                raise SystemExit(f"예제 시나리오가 없습니다: {sid}")
            entries.update(_example_files(root, f"examples/{sid}"))
        card = _hotspot_module().build_announcement(Path(tmp) / ANNOUNCEMENT_EXAMPLE)
        entries.update(_example_files(card, f"examples/{ANNOUNCEMENT_EXAMPLE}"))
    problems = check_entries(entries)
    if problems:
        raise SystemExit("키트에 넣을 수 없는 내용이 있습니다:\n  - " + "\n  - ".join(problems))
    return dict(sorted(entries.items()))


def check_entries(entries: dict[str, bytes]) -> list[str]:
    """이름·본문 검사. 내용은 출력하지 않고 파일 이름만 보고한다."""
    problems: list[str] = []
    for name, data in entries.items():
        low = name.lower()
        if any(part in low for part in FORBIDDEN_NAME_PARTS) or low.startswith("/") or ".." in low.split("/"):
            problems.append(f"금지된 파일 이름: {name}")
        if Path(name).suffix in TEXT_SUFFIXES:
            text = data.decode("utf-8", errors="replace")
            for pat in FORBIDDEN_TEXT_PATTERNS:
                if pat.search(text):
                    problems.append(f"금지된 내용 패턴({pat.pattern[:20]}…): {name}")
    # 예제 시나리오 ID 는 허용 목록뿐이어야 한다
    import json  # noqa: PLC0415

    for name, data in entries.items():
        if name.endswith("/scenario.json"):
            try:
                sid = json.loads(data.decode("utf-8")).get("id")
            except (ValueError, UnicodeDecodeError):
                sid = None
            if sid not in EXAMPLES or name != f"examples/{sid}/scenario.json":
                problems.append(f"허용되지 않은 예제 시나리오: {name}")
        if name.endswith("announcement.json") and name != f"examples/{ANNOUNCEMENT_EXAMPLE}/announcement.json":
            problems.append(f"허용되지 않은 제작 예정 카드: {name}")
    return problems


def write_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()


def build(output: Path = DEFAULT_OUTPUT) -> list[str]:
    entries = build_entries()
    Path(output).write_bytes(write_zip(entries))
    return list(entries)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="시나리오 작성 키트 ZIP 생성")
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT), help="출력 ZIP 경로 (기본: 저장소 루트의 scenario-authoring-kit.zip)")
    ap.add_argument("--list", action="store_true", help="파일 목록만 출력하고 ZIP 은 만들지 않음")
    args = ap.parse_args(argv)
    if args.list:
        for name in build_entries():
            print(name)
        return 0
    names = build(Path(args.output))
    print(f"작성 키트 생성: {args.output} ({len(names)}개 파일). 커밋하지 마세요 (Git 무시 대상).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
