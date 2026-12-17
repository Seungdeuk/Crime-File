"""작성 보조 경고(린트). 서사의 완성도를 보장하지 않는 '힌트'일 뿐이며 로딩을 막지 않는다."""
from pathlib import PurePosixPath

from .issues import Issue, warning
from .models import EvidenceKind, ResolvedVariant, RoundType

LONG_TEXT = 800
# 증거 ID·이미지 파일명에 쓰면 정답을 암시하는 단어 (소문자 부분 문자열, `_` 는 `-` 로 보고 비교)
HINT_WORDS = ("culprit", "killer", "guilty", "murderer", "decisive", "red-herring", "redherring", "macguffin", "smoking-gun", "answer", "solution")


def info(code: str, path: str, message: str) -> Issue:
    """정보 수준 항목(오류도 경고도 아님). `issues.Issue` 를 재사용하되 level 만 `info` 이다."""
    return Issue("info", code, path, message)


def _hint_words(name: str) -> list[str]:
    low = name.lower().replace("_", "-")
    return [w for w in HINT_WORDS if w in low]


def _texts(rv: ResolvedVariant):
    for c in rv.characters:
        r = c.role
        yield f"roles.{c.id}", [r.relationToVictim, r.whereabouts, r.goal, r.actingNotes, r.culpritBrief or "", *r.knownFacts, *r.secrets]
        for u in r.privateUpdates:
            yield f"roles.{c.id}.privateUpdates({u.id})", [u.body]
    for e in rv.evidence:
        cont = e.content
        if e.type == "text":
            yield f"evidence({e.id})", list(cont.paragraphs)
        elif e.type == "record":
            yield f"evidence({e.id})", list(cont.lines)
        elif e.type == "chat":
            yield f"evidence({e.id})", [m.text for m in cont.messages]
    yield "solution", list(rv.solution.truth)


def _lint_scene(rv: ResolvedVariant, prefix: str) -> list[Issue]:
    out: list[Issue] = []
    for i, r in enumerate(rv.rounds):
        if r.type != RoundType.scene:
            continue
        p = f"{prefix}:rounds({r.id})"
        if not r.image:
            out.append(warning("LINT_SCENE_NO_IMAGE", p, "`scene` 라운드에 image 가 없습니다. 사건 현장 이미지를 넣으세요."))
        if i + 1 >= len(rv.rounds) or rv.rounds[i + 1].type != RoundType.investigation:
            out.append(warning("LINT_SCENE_NOT_BEFORE_INVESTIGATION", p, "`scene` 라운드의 진행 버튼은 '수사 시작'입니다. 바로 다음에 investigation 라운드를 두세요."))
    return out


# 오브젝트 이름에 쓰면 중요한 물건을 알려 주는 말
LABEL_HINTS = ("범인", "증거", "단서", "결정적", "흉기", "수상", "숨긴", "숨겨")


def _lint_hotspots(rv: ResolvedVariant) -> list[Issue]:
    out: list[Issue] = []
    for loc in rv.locations:
        for h in loc.hotspots:
            names = [h.id, h.label]
            if h.zoomImage:
                names.append(PurePosixPath(h.zoomImage).name)
            if any(_hint_words(n) for n in names) or any(w in h.label for w in LABEL_HINTS):
                out.append(warning("LINT_HOTSPOT_HINT", f"scenario.json:locations({loc.id}).hotspots({h.id})", "오브젝트의 ID·이름·파일명이 중요도를 알려 줄 수 있습니다. 보이는 모습만 중립적으로 쓰세요."))
    return out


def _lint_relation_map(rv: ResolvedVariant, prefix: str) -> list[Issue]:
    """전체 관계도(모두가 보는 선)가 일부 인물에게만 몰려 눈에 띄지 않는지.

    관계도용 새 필드(victim·victimTie·label)를 하나라도 쓴 시나리오만 본다 (기존 시나리오의 검증 결과는 그대로).
    """
    relations = [r for c in rv.characters for r in c.role.relations]
    if not (rv.victim or any(c.victimTie for c in rv.characters) or any(r.label for r in relations)):
        return []
    out: list[Issue] = []
    tied = sum(1 for c in rv.characters if c.victimTie)
    if 0 < tied < len(rv.characters):
        out.append(warning("LINT_VICTIM_TIE_PARTIAL", f"{prefix}:characters", "victimTie 를 일부 인물에게만 썼습니다. 관계도에서 눈에 띄지 않게 모두 쓰거나 모두 비우세요."))
    linked = {x for c in rv.characters for r in c.role.relations if r.public for x in (c.id, r.to)}
    if linked and set(rv.cast) - linked:
        out.append(warning("LINT_PUBLIC_RELATION_UNEVEN", f"{prefix}:roles", "공개 관계가 하나도 없는 인물이 있습니다. 전체 관계도에서 그 인물만 떨어져 보입니다."))
    labelled = {bool(r.label) for r in relations if r.public}
    if len(labelled) > 1:
        out.append(warning("LINT_RELATION_LABEL_PARTIAL", f"{prefix}:roles", "공개 관계 중 일부에만 label 이 있습니다. 모두 쓰거나 모두 비우세요."))
    return out


def lint_resolved(rv: ResolvedVariant, prefix: str) -> list[Issue]:
    out: list[Issue] = []
    out += _lint_scene(rv, prefix)
    out += _lint_relation_map(rv, prefix)
    out += _lint_hotspots(rv)
    culprit = rv.solution.culpritId
    pointing = [e for e in rv.evidence if culprit in e.tags.pointsTo]
    if not pointing:
        out.append(warning("LINT_NO_CULPRIT_EVIDENCE", f"{prefix}:evidence", "범인을 가리키는(tags.pointsTo) 증거가 하나도 없습니다. 플레이어가 범인을 추리할 근거가 있는지 확인하세요."))
    elif len(pointing) < 2:
        out.append(warning("LINT_FEW_CULPRIT_EVIDENCE", f"{prefix}:evidence", "범인을 가리키는 증거가 1개뿐입니다. 놓치면 풀기 어려우니 의도한 난이도인지 확인하고, 다른 추리 경로를 두는 것을 권장합니다."))
    if not any(e.mandatory for e in rv.evidence):
        out.append(info("LINT_NO_MANDATORY_EVIDENCE", f"{prefix}:evidence", "필수(자동 공개) 증거가 없습니다. 조사와 공유로만 증거가 공개됩니다."))
    multi = [e.id for e in rv.evidence if len(e.availableRounds) > 1]
    if multi:
        out.append(info("LINT_MULTI_ROUND_EVIDENCE", f"{prefix}:evidence", f"availableRounds 가 2개 이상인 증거가 {len(multi)}개 있습니다. 라운드별로 증거를 나누려면 하나만 쓰세요."))
    for field in ("summary", "timeline", "answerGuide", "fullScript"):
        filled = {bool(getattr(c.role, field)) for c in rv.characters}
        if len(filled) > 1:
            out.append(warning("LINT_ROLE_STRUCTURE_ASYMMETRIC", f"{prefix}:roles", f"roles.{field} 를 일부 역할만 썼습니다. 화면 모양으로 역할이 구별되지 않게 모두 쓰거나 모두 비우세요."))
    if rv.solution.evidenceNotes and not rv.options.revealAllEvidenceAfterGame:
        out.append(warning("LINT_NOTES_NOT_SHOWN", f"{prefix}:solution.evidenceNotes", "options.revealAllEvidenceAfterGame 이 꺼져 있어 evidenceNotes 는 표시되지 않습니다."))
    # ── 증거 분류 태그(tags.kind): 제작·검수용. 엔진은 비율·개수를 강제하지 않는다 ──
    kinds = [e.tags.kind for e in rv.evidence]
    tagged = [k for k in kinds if k is not None]
    if tagged and len(tagged) < len(kinds):
        out.append(info("LINT_KIND_PARTIAL", f"{prefix}:evidence", f"tags.kind 가 일부 증거({len(tagged)}/{len(kinds)})에만 있습니다. 쓸 거면 모든 증거에 쓰는 것을 권장합니다."))
    if EvidenceKind.decisive not in tagged:
        out.append(info("LINT_NO_DECISIVE", f"{prefix}:evidence", "tags.kind 가 decisive 인 증거가 없습니다."))
    for e in rv.evidence:
        if e.mandatory and e.tags.kind == EvidenceKind.red_herring:
            out.append(warning("LINT_MANDATORY_RED_HERRING", f"{prefix}:evidence({e.id})", "필수(자동 공개) 증거가 red_herring 입니다. 모두에게 공개되는 증거가 오도 용도인지 확인하세요."))
    # ── 정답을 암시하는 증거 ID·이미지 파일명 ──
    for e in rv.evidence:
        names = [("id", e.id)]
        if e.type == "image":
            names.append(("파일명", PurePosixPath(e.content.asset).name))
        for label, name in names:
            hits = _hint_words(name)
            if hits:
                out.append(warning("LINT_ID_HINT", f"{prefix}:evidence({e.id})", f"증거 {label}에 정답을 암시하는 단어({', '.join(hits)})가 있습니다. 중립적인 이름을 쓰세요."))
    for where, texts in _texts(rv):
        if any(len(t) > LONG_TEXT for t in texts):
            out.append(warning("LINT_LONG_TEXT", f"{prefix}:{where}", f"{LONG_TEXT}자를 넘는 텍스트가 있습니다. 모바일 화면에서 읽기 어려울 수 있습니다."))
    return out
