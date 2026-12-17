"""Pydantic 모델의 JSON Schema 에서 필드 레퍼런스 표(markdown)를 생성한다.

SCENARIO_GUIDE.md 의 `<!-- BEGIN:FIELD_REFERENCE -->` ~ `<!-- END:FIELD_REFERENCE -->` 사이가 이 출력으로 채워진다.
"""
from pydantic import BaseModel

from .models import Announcement, Scenario, Variant

BEGIN = "<!-- BEGIN:FIELD_REFERENCE -->"
END = "<!-- END:FIELD_REFERENCE -->"

# (섹션 제목, 모델 이름, 설명) — 문서에 나오는 순서
SECTIONS_SCENARIO = [
    ("Scenario", "scenario.json 최상위"),
    ("EstimatedMinutes", "`estimatedMinutes`"),
    ("Options", "`options`"),
    ("Victim", "`victim` (관계도 가운데의 피해자)"),
    ("Location", "`locations[]`"),
    ("Area", "`locations[].mapArea` (그림 위 영역)"),
    ("Hotspot", "`locations[].hotspots[]` (`hotspot` 방식의 오브젝트)"),
    ("Character", "`characters[]` (공통 캐릭터 풀, 공개 정보만)"),
    ("Round", "`rounds[]`"),
    ("Advance", "`rounds[].advance`"),
    ("Investigation", "`rounds[].investigation`"),
    ("CaseRecord", "`caseRecords[]` (공개 사건 기록, scenario.json 과 variants 공통)"),
]
SECTIONS_VARIANT = [
    ("Variant", "variants/<인원>.json 최상위"),
    ("CharacterPatch", "`characterPatches.<id>`"),
    ("RoundPatch", "`roundPatches.<id>`"),
    ("AdvancePatch", "`roundPatches.<id>.advance`"),
    ("InvestigationPatch", "`roundPatches.<id>.investigation`"),
    ("Role", "`roles.<id>` (비공개 역할)"),
    ("Relation", "`roles.<id>.relations[]`"),
    ("PrivateUpdate", "`roles.<id>.privateUpdates[]`"),
    ("RoleTimelineEntry", "`roles.<id>.timeline[]` (개인 행적)"),
    ("EvidenceTags", "`evidence[].tags`"),
    ("TextEvidence", "`evidence[]` — `type: text`"),
    ("TextContent", "`content` (text)"),
    ("ImageEvidence", "`evidence[]` — `type: image`"),
    ("ImageContent", "`content` (image)"),
    ("ChatEvidence", "`evidence[]` — `type: chat`"),
    ("ChatContent", "`content` (chat)"),
    ("ChatMessage", "`content.messages[]` (chat)"),
    ("RecordEvidence", "`evidence[]` — `type: record`"),
    ("RecordContent", "`content` (record)"),
    ("Puzzle", "`puzzles[]` (퍼즐형 증거, `hotspot` 방식)"),
    ("PuzzleInput", "`puzzles[].input`"),
    ("Solution", "`solution`"),
    ("TimelineEntry", "`solution.timeline[]`"),
    ("KeyEvidence", "`solution.keyEvidence[]`"),
    ("EvidenceNote", "`solution.evidenceNotes.<증거 ID>`"),
    ("CharacterReveal", "`solution.characterReveals.<캐릭터 ID>`"),
]


def _type_of(prop: dict) -> str:
    if "$ref" in prop:
        return f"`{prop['$ref'].rsplit('/', 1)[-1]}`"
    if "anyOf" in prop:
        parts = [_type_of(p) for p in prop["anyOf"] if p.get("type") != "null"]
        nullable = any(p.get("type") == "null" for p in prop["anyOf"])
        return " \\| ".join(parts) + (" (또는 null)" if nullable else "")
    if "oneOf" in prop:
        return " \\| ".join(_type_of(p) for p in prop["oneOf"])
    if "enum" in prop:
        return "`" + "` \\| `".join(str(v) for v in prop["enum"]) + "`"
    if "const" in prop:
        return f"`{prop['const']}`"
    t = prop.get("type", "any")
    if t == "array":
        inner = _type_of(prop.get("items", {}))
        return f"{inner} 목록"
    if t == "object":
        if "additionalProperties" in prop and isinstance(prop["additionalProperties"], dict):
            return f"객체 (키: ID, 값: {_type_of(prop['additionalProperties'])})"
        return "객체"
    t = {"string": "문자열", "integer": "정수", "boolean": "true/false", "number": "숫자"}.get(t, t)
    notes = []
    if "minimum" in prop or "maximum" in prop:
        notes.append(f"{prop.get('minimum', '')}~{prop.get('maximum', '')}")
    if "minLength" in prop and prop["minLength"] > 1:
        notes.append(f"길이≥{prop['minLength']}")
    if "pattern" in prop:
        notes.append("ID 형식")
    return t + (f" ({', '.join(notes)})" if notes else "")


def _constraint(prop: dict) -> str:
    notes = []
    for key, label in (("minItems", "최소 {} 개"), ("minLength", None)):
        if key == "minItems" and prop.get(key):
            notes.append(label.format(prop[key]))
    return ", ".join(notes)


def _table(defn: dict) -> str:
    required = set(defn.get("required", []))
    rows = ["| 필드 | 필수 | 형식 | 기본값 | 설명 |", "|---|---|---|---|---|"]
    for name, prop in defn.get("properties", {}).items():
        # alias(from) 는 스키마에 alias 이름으로 나온다
        req = "필수" if name in required else "선택"
        default = ""
        if "default" in prop and name not in required:
            d = prop["default"]
            if d is None:
                default = "없음"
            elif isinstance(d, bool):
                default = "`" + str(d).lower() + "`"
            else:
                default = f"`{d}`" if d not in ("", [], {}) else "비어 있음"
        desc = (prop.get("description") or "").replace("\n", " ").replace("|", "\\|")
        extra = _constraint(prop)
        if extra:
            desc = f"{desc} ({extra})".strip()
        rows.append(f"| `{name}` | {req} | {_type_of(prop)} | {default} | {desc} |")
    return "\n".join(rows)


def _render(model: type[BaseModel], sections: list[tuple[str, str]]) -> str:
    schema = model.model_json_schema(by_alias=True)
    defs = dict(schema.get("$defs", {}))
    defs[model.__name__] = {k: v for k, v in schema.items() if k != "$defs"}
    out = []
    for name, where in sections:
        d = defs[name]
        doc = (d.get("description") or "").strip()
        out.append(f"#### {name} — {where}\n")
        if doc:
            out.append(f"{doc}\n")
        out.append(_table(d) + "\n")
    return "\n".join(out)


def _render_enums() -> str:
    """열거형(enum) 값 목록. 두 스키마의 $defs 에서 enum 을 모아 이름순으로 표시한다."""
    defs: dict = {}
    for model in (Scenario, Variant):
        defs.update(model.model_json_schema(by_alias=True).get("$defs", {}))
    rows = ["| 이름 | 허용 값 | 설명 |", "|---|---|---|"]
    for name in sorted(n for n, d in defs.items() if "enum" in d):
        d = defs[name]
        desc = (d.get("description") or "").replace(chr(10), " ").replace("|", chr(92) + "|")
        rows.append(f"| `{name}` | " + ", ".join(f"`{v}`" for v in d["enum"]) + f" | {desc} |")
    return chr(10).join(rows) + chr(10)


def render_field_reference() -> str:
    parts = [
        "> 이 절은 `backend/app/scenario/models.py` 에서 **자동 생성**됩니다. 직접 수정하지 마세요.",
        "> 갱신: `python -m app.scenario.schema` (backend 폴더에서)\n",
        "### A. scenario.json (공통 정의)\n",
        _render(Scenario, SECTIONS_SCENARIO),
        "### B. variants/<인원>.json (인원판 정의)\n",
        _render(Variant, SECTIONS_VARIANT),
        "### C. announcement.json (제작 예정 카드)\n",
        _render(Announcement, [("Announcement", "`<id>/announcement.json`"), ("EstimatedMinutes", "`estimatedMinutes`")]),
        "### D. 열거형 값\n",
        _render_enums(),
    ]
    return "\n".join(parts).rstrip() + "\n"


def replace_block(text: str, body: str) -> str:
    start = text.index(BEGIN) + len(BEGIN)
    end = text.index(END)
    return text[:start] + "\n" + body + text[end:]
