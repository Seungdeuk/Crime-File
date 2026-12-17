"""게임 종료 후 공개 DTO — 전체 증거 기록과 인물 해설.

**`views.result.build_truth`(FINISHED 전용)에서만 호출한다.** 작가가 켠 옵션·쓴 필드가 없으면 None 이라 응답에 키 자체가 없다.
증거 이미지 권한(`services.asset_access.can_view_asset`)과 같은 조건을 써야 한다.
"""
from ..context import AppContext
from ..scenario.models import ResolvedVariant
from ..services.refs import evidence_ref
from .evidence import evidence_content, player_names
from .game_dto import CharacterSecretDTO, EvidenceRecordDTO, EvidenceRecordItemDTO


def build_character_secrets(rv: ResolvedVariant) -> list[CharacterSecretDTO] | None:
    reveals = rv.solution.characterReveals
    if not reveals:
        return None
    return [CharacterSecretDTO(characterId=c, secrets=list(x.secrets), relationships=list(x.relationships),
                               motive=x.motive, notes=list(x.notes))
            for c in rv.cast if (x := reveals.get(c)) is not None]


def build_evidence_record(conn, ctx: AppContext, rv: ResolvedVariant, room) -> EvidenceRecordDTO | None:
    if not rv.options.revealAllEvidenceAfterGame:
        return None
    room_id, code = room["id"], room["code"]
    found = {r[0] for r in conn.execute("SELECT DISTINCT evidence_id FROM investigations WHERE room_id = ?", (room_id,))}
    shared = {r[0] for r in conn.execute("SELECT evidence_id FROM shared_evidence WHERE room_id = ?", (room_id,))}
    round_pos = {r.id: i for i, r in enumerate(rv.rounds)}
    round_title = {r.id: r.title for r in rv.rounds}
    loc_pos = {loc.id: i for i, loc in enumerate(rv.locations)}
    loc_name = {loc.id: loc.name for loc in rv.locations}
    key = {k.evidenceId: k.explanation for k in rv.solution.keyEvidence}
    refs = {e.id: evidence_ref(ctx, room_id, e.id) for e in rv.evidence}
    finders: dict[str, set[str]] = {}
    for r in conn.execute("SELECT evidence_id, player_id FROM investigations WHERE room_id = ?", (room_id,)):
        finders.setdefault(r["evidence_id"], set()).add(r["player_id"])
    names = player_names(conn, rv, room_id)
    spot_rounds = {r.id for r in rv.rounds if r.investigation and r.investigation.mode.value == "hotspot"}
    labels = {(loc.id, h.id): h.label for loc in rv.locations for h in loc.hotspots}

    items = []
    # 게임이 끝났으므로 읽기 좋은 순서: 처음 조사할 수 있던 라운드 → 장소 → 파일 순서
    for e in sorted(rv.evidence, key=lambda e: (min(round_pos.get(r, 0) for r in e.availableRounds), loc_pos.get(e.locationId, 0))):
        note = rv.solution.evidenceNotes.get(e.id)
        if e.id in found:
            status = "shared" if e.id in shared else "unshared"
        else:
            status = "auto" if e.id in shared else "missed"
        items.append(EvidenceRecordItemDTO(
            ref=refs[e.id], title=e.title, type=e.type, locationName=loc_name.get(e.locationId, e.locationId),
            rounds=[round_title[r] for r in sorted(e.availableRounds, key=lambda r: round_pos.get(r, 0)) if r in round_title],
            status=status, content=evidence_content(code, rv, e, refs[e.id]),
            meaning=note.meaning if note else None,
            category=note.category.value if note and note.category else None,
            explanation=key.get(e.id),
            links=[refs[x] for x in (note.links if note else []) if x in refs],
            foundBy=[name for pid, name in names if pid in finders.get(e.id, set())],
            objectName=labels.get((e.locationId, e.hotspotId)) if spot_rounds.intersection(e.availableRounds) else None))
    count = {s: sum(1 for i in items if i.status == s) for s in ("shared", "unshared", "auto", "missed")}
    return EvidenceRecordDTO(total=len(items), found=count["shared"] + count["unshared"], autoRevealed=count["auto"],
                             missed=count["missed"], items=items)
