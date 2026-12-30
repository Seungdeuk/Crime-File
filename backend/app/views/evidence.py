"""증거함·조사 DTO 빌더 (계약 §3.4).

- location 모드: 장소를 고르기 전에는 증거 정보(제목·힌트·개수)가 전혀 나가지 않는다.
- evidence 모드: 현재 라운드 대상 증거를 봉인 카드(ref·제목·힌트·opened)로 보여준다 (방별 고정 섞기 순서).
- 모든 증거 카드는 같은 모양이다. kind/pointsTo/mandatory/availableRounds/내부 증거 ID/이미지 파일 경로는 어디에도 없다.
"""
from ..context import AppContext
from ..engine import puzzles, rules
from ..scenario.models import Evidence, ResolvedVariant
from ..services.refs import display_order_key, evidence_ref, hotspot_order_key, hotspot_ref, puzzle_ref
from .assets import asset_url, make_image
from .game_dto import (AreaDTO, ChatMessageDTO, EvidenceBoxesDTO, EvidenceCardDTO, EvidenceContentDTO, HotspotDTO,
                       InvestigationDTO, InvestigationLocationDTO, LocationDetailDTO, LogEntryDTO, LogRoundDTO,
                       ObjectResultDTO, PlaceDTO, SealedCardDTO)


def _current_round(rv: ResolvedVariant, room):
    idx = room["round_index"]
    if 0 <= idx < len(rv.rounds):
        return rv.rounds[idx]
    return None


def _location_detail(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str, rnd, loc, owned: set[str]) -> LocationDetailDTO:
    """이번 라운드에 들어간 장소의 상세. 결과는 이번 라운드에 조사한 오브젝트에만 붙는다."""
    room_id, code = room["id"], room["code"]
    now_checked, before = set(), set()
    for r in conn.execute("SELECT round_id, hotspot_id FROM hotspot_checks WHERE room_id = ? AND player_id = ? AND location_id = ?",
                          (room_id, player_id, loc.id)):
        (now_checked if r["round_id"] == rnd.id else before).add(r["hotspot_id"])
    mine_puzzles = {r[0] for r in conn.execute("SELECT puzzle_id FROM puzzle_progress WHERE room_id = ? AND player_id = ?",
                                              (room_id, player_id))}
    objects = []
    for h in sorted(loc.hotspots, key=lambda h: hotspot_order_key(ctx, room_id, loc.id, h.id)):
        ref = hotspot_ref(ctx, room_id, loc.id, h.id)
        item = HotspotDTO(ref=ref, label=h.label, x=h.x, y=h.y, w=h.w, h=h.h,
                          checked=h.id in now_checked, checkedBefore=h.id in before)
        if h.id in now_checked:
            mine = sorted((e for e in rv.evidence if e.id in owned and e.locationId == loc.id and e.hotspotId == h.id),
                          key=lambda e: display_order_key(ctx, room_id, e.id))
            item.result = ObjectResultDTO(note=h.note, zoomImage=make_image(code, rv, h.zoomImage, "hotzoom", ref),
                                          evidenceRefs=[evidence_ref(ctx, room_id, e.id) for e in mine])
        puzzle = puzzles.at_hotspot(rv, loc.id, h.id)
        if puzzle and puzzle.id in mine_puzzles:
            item.puzzleRef = puzzle_ref(ctx, room_id, puzzle.id)
        objects.append(item)
    return LocationDetailDTO(image=make_image(code, rv, loc.detailImage, "locdetail", loc.id),
                             objectsLeft=max(0, rnd.investigation.objectsPerLocation - len(now_checked)), objects=objects)


def player_names(conn, rv: ResolvedVariant, room_id: str) -> list[tuple[str, str]]:
    """(player_id, '인물 이름 (닉네임)') 좌석 순. 배역이 있는 참가자만."""
    names = {c.id: c.name for c in rv.characters}
    rows = conn.execute("SELECT id, nickname, character_id FROM players WHERE room_id = ? ORDER BY seat_no", (room_id,))
    return [(r["id"], f"{r['nickname']}({names[r['character_id']]})") for r in rows if r["character_id"] in names]


def build_investigation_log(conn, rv: ResolvedVariant, room) -> list[LogRoundDTO] | None:
    """끝난 hotspot 수사 라운드의 '누가 어느 장소를 조사했는가'. 오브젝트·증거·시각·횟수는 담지 않는다."""
    if room["status"] == "LOBBY":
        return None
    over = room["status"] in ("RESULT", "FINISHED")
    out = []
    for i, r in enumerate(rv.rounds):
        inv = r.investigation
        if inv is None or inv.mode.value != "hotspot" or not (over or i < room["round_index"]):
            continue
        visits: dict[str, set[str]] = {}
        for row in conn.execute("SELECT player_id, location_id FROM location_visits WHERE room_id = ? AND round_id = ?",
                                (room["id"], r.id)):
            visits.setdefault(row["player_id"], set()).add(row["location_id"])
        entries = [LogEntryDTO(playerId=pid, name=name,
                               locations=[loc.name for loc in rv.locations if loc.id in visits.get(pid, set())])
                   for pid, name in player_names(conn, rv, room["id"])]
        out.append(LogRoundDTO(roundIndex=i, roundTitle=r.title, entries=entries))
    return out or None


def build_investigation(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str) -> InvestigationDTO | None:
    """현재 단계가 investigation(main)일 때만 값을 돌려준다."""
    if room["status"] != "RUNNING" or room["sub"] != "main":
        return None
    rnd = _current_round(rv, room)
    if rnd is None or rnd.investigation is None or rnd.type.value != "investigation":
        return None
    inv = rnd.investigation
    mode = inv.mode.value
    code, room_id = room["code"], room["id"]
    owned = {r[0] for r in conn.execute("SELECT evidence_id FROM investigations WHERE room_id = ? AND player_id = ?",
                                        (room_id, player_id))}
    if mode != "evidence":
        visited = {r[0] for r in conn.execute(
            "SELECT location_id FROM location_visits WHERE room_id = ? AND player_id = ? AND round_id = ?",
            (room_id, player_id, rnd.id))}
        used = len(visited)
    else:
        visited = set()
        used = conn.execute("SELECT COUNT(*) FROM investigations WHERE room_id = ? AND player_id = ? AND round_id = ?",
                            (room_id, player_id, rnd.id)).fetchone()[0]
    by_id = {loc.id: loc for loc in rv.locations}
    locations = []
    for lid in inv.locations:
        loc = by_id.get(lid)
        if loc is None:
            continue
        dto = InvestigationLocationDTO(id=loc.id, name=loc.name, description=loc.description,
                                       image=make_image(code, rv, loc.image, "locprev", loc.id),
                                       visited=lid in visited)
        if mode == "hotspot":
            if loc.mapArea:
                dto.mapArea = AreaDTO(x=loc.mapArea.x, y=loc.mapArea.y, w=loc.mapArea.w, h=loc.mapArea.h)
            if lid in visited:
                dto.detail = _location_detail(conn, ctx, rv, room, player_id, rnd, loc, owned)
        if mode == "evidence":
            evs = sorted(rules.evidence_available(rv, rnd.id, lid), key=lambda e: display_order_key(ctx, room_id, e.id))
            dto.cards = [SealedCardDTO(ref=evidence_ref(ctx, room_id, e.id), title=e.title, teaser=e.teaser,
                                       opened=e.id in owned) for e in evs]
        locations.append(dto)
    out = InvestigationDTO(mode=mode, chargesTotal=inv.charges, chargesLeft=max(0, inv.charges - used), locations=locations)
    if mode == "hotspot":
        out.objectsPerLocation = inv.objectsPerLocation
        out.roundNo = sum(1 for r in rv.rounds[:room["round_index"] + 1] if r.type.value == "investigation")
        out.siteMap = make_image(code, rv, rv.siteMap, "sitemap")
    return out


def _typed_content(code: str, rv: ResolvedVariant, e: Evidence, ref: str) -> EvidenceContentDTO:
    c = e.content
    if e.type == "text":
        return EvidenceContentDTO(paragraphs=list(c.paragraphs))
    if e.type == "image":
        if c.listenOnly:
            from ..scenario.listening import listening_record
            return EvidenceContentDTO(interaction="audio", audioUrl=asset_url(code, "audio", ref),
                                      transcript=listening_record(c.transcript, c.audioCaption))
        return EvidenceContentDTO(image=make_image(code, rv, c.asset, "evidence", ref), caption=c.caption,
                                  transcript=c.transcript, interaction=c.interaction,
                                  audioUrl=asset_url(code, "audio", ref) if c.audio else None,
                                  audioCaption=c.audioCaption)
    if e.type == "chat":
        return EvidenceContentDTO(participants=list(c.participants),
                                  messages=[ChatMessageDTO(sender=m.from_, text=m.text, time=m.time) for m in c.messages])
    return EvidenceContentDTO(heading=c.heading, lines=list(c.lines))


def evidence_content(code: str, rv: ResolvedVariant, e: Evidence, ref: str) -> EvidenceContentDTO:
    out = _typed_content(code, rv, e, ref)
    if e.presentation:
        out.presentation = e.presentation
    return out


def build_evidence_boxes(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str) -> EvidenceBoxesDTO | None:
    """게임이 시작된 뒤(status != LOBBY) 개인·공용 증거함과 조사한 장소."""
    if room["status"] == "LOBBY":
        return None
    room_id, code = room["id"], room["code"]
    ev_by_id = {e.id: e for e in rv.evidence}
    loc_by_id = {loc.id: loc for loc in rv.locations}
    round_title = {r.id: r.title for r in rv.rounds}
    mine_rows = conn.execute("SELECT evidence_id, location_id, round_id, created_at FROM investigations "
                             "WHERE room_id = ? AND player_id = ? ORDER BY created_at, id", (room_id, player_id)).fetchall()
    shared_rows = conn.execute("SELECT evidence_id, round_id FROM shared_evidence WHERE room_id = ? "
                               "ORDER BY created_at, rowid", (room_id,)).fetchall()
    shared_ids = {r["evidence_id"] for r in shared_rows}
    mine_round = {r["evidence_id"]: r["round_id"] for r in mine_rows}

    def card(e: Evidence, round_id: str) -> EvidenceCardDTO:
        ref = evidence_ref(ctx, room_id, e.id)
        loc = loc_by_id.get(e.locationId)
        return EvidenceCardDTO(ref=ref, title=e.title, type=e.type, locationId=e.locationId,
                               locationName=loc.name if loc else e.locationId,
                               acquiredRound=round_title.get(round_id, round_id), content=evidence_content(code, rv, e, ref),
                               shared=e.id in shared_ids)

    mine = [card(ev_by_id[r["evidence_id"]], r["round_id"]) for r in mine_rows if r["evidence_id"] in ev_by_id]
    shared = []
    for r in shared_rows:
        e = ev_by_id.get(r["evidence_id"])
        if e is not None:
            shared.append(card(e, mine_round.get(e.id, r["round_id"])))

    # 조사한 장소: 장소 선택 기록 + 증거를 얻은 장소 (처음 조사한 순서)
    first: dict[str, tuple[int, int]] = {}
    seq = 0
    for r in conn.execute("SELECT location_id, created_at FROM location_visits WHERE room_id = ? AND player_id = ? "
                          "ORDER BY created_at, rowid", (room_id, player_id)):
        first.setdefault(r["location_id"], (r["created_at"], seq))
        seq += 1
    for r in mine_rows:
        first.setdefault(r["location_id"], (r["created_at"], seq))
        seq += 1
    places = []
    for lid, _ in sorted(first.items(), key=lambda kv: kv[1]):
        loc = loc_by_id.get(lid)
        if loc is None:
            continue
        places.append(PlaceDTO(id=loc.id, name=loc.name, description=loc.description,
                               image=make_image(code, rv, loc.image, "locprev", loc.id),
                               detailImage=make_image(code, rv, loc.detailImage, "locdetail", loc.id)))
    return EvidenceBoxesDTO(mine=mine, shared=shared, places=places)
