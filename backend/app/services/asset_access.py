"""에셋 열람 권한 — 이미지 접근 판단의 **유일한 지점** (계약 §3.5).

이미지는 정적 서빙하지 않고 인증된 API 로만 제공한다. 라우트는 `can_view_asset` 이 True 일 때만 파일을 읽는다.
`asset_ref = "<kind>:<key>"`. key 가 없는 종류(`victim` `briefing` `sitemap`, 선택적으로 `truth`)는 `"victim"` 또는 `"victim:"`.

| kind | key | 열람 조건 |
| victim briefing sitemap | – | 게임 시작 후(LOBBY 제외) |
| portrait | 캐릭터 ref (방별 불투명) | 게임 진행 중·결과·종료 (RUNNING/RESULT/FINISHED) |
| round | roundId | 그 라운드에 도달 |
| locprev | locationId | 시작 후 (스포일러 없는 미리보기) |
| locdetail | locationId | 본인이 그 장소를 조사함 (location_visits 또는 그 장소 증거 보유) |
| hotzoom | 오브젝트 ref (방별 불투명) | 본인이 그 오브젝트를 조사함 (hotspot_checks) |
| puzzle | 퍼즐 ref (방별 불투명) | 본인이 발견했고 지금 라운드에서 볼 수 있음. 또는 FINISHED |
| pu | 개인 정보 ref (방별 불투명) | 본인 역할의 개인 정보이고 공개 라운드에 도달 |
| evidence, audio | 증거 ref | 본인이 조사했거나 공용 증거함에 있음. 또는 FINISHED 이고 `revealAllEvidenceAfterGame` |
| truth | (없음 또는 캐릭터 ID) | 방이 FINISHED |
| ending | characterId | 방이 FINISHED |

`views.assets.build_images` 와 각 DTO 는 이 조건을 이미 만족하는 이미지의 URL 만 만든다.
"""
import re
import sqlite3
from dataclasses import dataclass

from ..context import AppContext
from ..engine import puzzles
from ..scenario.models import ResolvedVariant
from ..scenario.queries import round_index
from .refs import resolve_evidence, resolve_hotspot, resolve_portrait, resolve_private_update, resolve_puzzle
from .scenarios import get_pinned_variant

_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}\Z")
_KEYLESS = ("victim", "briefing", "sitemap")
KINDS = _KEYLESS + ("portrait", "round", "locprev", "locdetail", "pu", "evidence", "audio", "truth", "ending", "hotzoom", "puzzle")


def asset_ref(kind: str, key: str | None = None) -> str:
    return f"{kind}:{key or ''}"


@dataclass(frozen=True)
class AssetFile:
    rel: str  # scenario `assets/` 기준 상대경로
    folder: str  # "public" | "private"
    label: str  # 검증 메시지용 (응답에는 나가지 않는다)


def _split(ref: str) -> tuple[str, str] | None:
    if not isinstance(ref, str) or len(ref) > 80:
        return None
    kind, _, key = ref.partition(":")
    if kind not in KINDS:
        return None
    if key and not _KEY_RE.match(key):
        return None
    return kind, key


def locate_asset(rv: ResolvedVariant, kind: str, key: str, *, character_id: str | None = None,
                 resolve_ref=None, resolve_pu=None, resolve_char=None, resolve_spot=None,
                 resolve_puz=None) -> AssetFile | None:
    """kind/key 가 가리키는 파일 경로 (권한과 무관한 순수 조회). 없으면 None."""
    if kind in _KEYLESS:
        if key:
            return None
        rel = {"victim": rv.victimPortrait, "briefing": rv.briefingImage, "sitemap": rv.siteMap}[kind]
        return AssetFile(rel, "public", kind) if rel else None
    if kind == "portrait":
        c = resolve_char(key) if (resolve_char and key) else None
        return AssetFile(c.portrait, "public", kind) if c is not None and c.portrait else None
    if kind == "round":
        r = next((x for x in rv.rounds if x.id == key), None)
        return AssetFile(r.image, "public", "round") if r is not None and r.image else None
    if kind in ("locprev", "locdetail"):
        loc = next((x for x in rv.locations if x.id == key), None)
        if loc is None:
            return None
        if kind == "locprev":
            return AssetFile(loc.image, "public", kind) if loc.image else None
        return AssetFile(loc.detailImage, "private", kind) if loc.detailImage else None
    if kind == "hotzoom":
        found = resolve_spot(key) if (resolve_spot and key) else None
        return AssetFile(found[1].zoomImage, "private", kind) if found is not None and found[1].zoomImage else None
    if kind == "puzzle":
        z = resolve_puz(key) if (resolve_puz and key) else None
        return AssetFile(z.image, "private", kind) if z is not None and z.image else None
    if kind == "pu":
        if character_id is None:
            return None
        try:
            role = rv.character(character_id).role
        except KeyError:
            return None
        u = resolve_pu(role, key) if (resolve_pu and key) else None  # key 는 방별 불투명 ref (원본 ID 로는 찾지 못한다)
        return AssetFile(u.image, "private", kind) if u is not None and u.image else None
    if kind in ("evidence", "audio"):
        e = resolve_ref(key) if (resolve_ref and key) else None
        if e is None or e.type != "image":
            return None
        if kind == "audio":
            return AssetFile(e.content.audio, "private", kind) if e.content.audio else None
        if e.content.listenOnly:
            return None
        return AssetFile(e.content.asset, "private", kind)
    if kind == "truth":
        if key and key not in rv.cast:
            return None
        return AssetFile(rv.solution.truthImage, "private", kind) if rv.solution.truthImage else None
    if kind == "ending":
        rel = rv.solution.endingImages.get(key) if key else None
        return AssetFile(rel, "private", kind) if rel else None
    return None


def _has_visited(conn, room_id: str, player_id: str, location_id: str) -> bool:
    if conn.execute("SELECT 1 FROM location_visits WHERE room_id = ? AND player_id = ? AND location_id = ?",
                    (room_id, player_id, location_id)).fetchone():
        return True
    return conn.execute("SELECT 1 FROM investigations WHERE room_id = ? AND player_id = ? AND location_id = ?",
                        (room_id, player_id, location_id)).fetchone() is not None


def _evidence_viewable(conn, room_id: str, player_id: str, evidence_id: str) -> bool:
    if conn.execute("SELECT 1 FROM investigations WHERE room_id = ? AND player_id = ? AND evidence_id = ?",
                    (room_id, player_id, evidence_id)).fetchone():
        return True
    return conn.execute("SELECT 1 FROM shared_evidence WHERE room_id = ? AND evidence_id = ?",
                        (room_id, evidence_id)).fetchone() is not None


def can_view_asset(conn: sqlite3.Connection, ctx: AppContext, viewer_player_id: str, room_id: str, asset_ref: str) -> bool:
    parts = _split(asset_ref)
    if parts is None:
        return False
    kind, key = parts
    player = conn.execute("SELECT character_id FROM players WHERE id = ? AND room_id = ?", (viewer_player_id, room_id)).fetchone()
    room = conn.execute("SELECT scenario_id, variant, scenario_hash, status, round_index, sub FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if player is None or room is None:
        return False
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
    if rv is None:
        return False
    found = locate_asset(rv, kind, key, character_id=player["character_id"],
                         resolve_ref=lambda k: resolve_evidence(ctx, room_id, rv, k),
                         resolve_pu=lambda role, k: resolve_private_update(ctx, room_id, role, k),
                         resolve_char=lambda k: resolve_portrait(ctx, room_id, rv, k),
                         resolve_spot=lambda k: resolve_hotspot(ctx, room_id, rv, k),
                         resolve_puz=lambda k: resolve_puzzle(ctx, room_id, rv, k))
    if found is None:
        return False
    status = room["status"]
    started = status != "LOBBY"
    if kind in _KEYLESS or kind == "locprev":
        return started
    if kind == "portrait":
        return status in ("RUNNING", "RESULT", "FINISHED")
    if kind == "round":
        idx = round_index(rv.rounds, key)
        return started and idx is not None and room["round_index"] >= idx
    if kind == "locdetail":
        return started and _has_visited(conn, room_id, viewer_player_id, key)
    if kind == "hotzoom":
        spot = resolve_hotspot(ctx, room_id, rv, key)
        if spot is None or not started:
            return False
        return conn.execute("SELECT 1 FROM hotspot_checks WHERE room_id = ? AND player_id = ? AND location_id = ? AND hotspot_id = ?",
                            (room_id, viewer_player_id, spot[0].id, spot[1].id)).fetchone() is not None
    if kind == "puzzle":
        z = resolve_puzzle(ctx, room_id, rv, key)
        if z is None or not started:
            return False
        if status == "FINISHED":
            return True
        idx = room["round_index"]
        if status != "RUNNING" or not 0 <= idx < len(rv.rounds):
            return False
        rnd = rv.rounds[idx]
        if not puzzles.access(z, rnd.id, rnd.type.value, room["sub"])[0]:  # 상태 응답과 같은 조건
            return False
        return conn.execute("SELECT 1 FROM puzzle_progress WHERE room_id = ? AND player_id = ? AND puzzle_id = ?",
                            (room_id, viewer_player_id, z.id)).fetchone() is not None
    if kind == "pu":
        if not started or room["round_index"] < 0:
            return False
        role = rv.character(player["character_id"]).role
        u = resolve_private_update(ctx, room_id, role, key)
        if u is None:
            return False
        idx = round_index(rv.rounds, u.visibleFromRound)
        return idx is not None and room["round_index"] >= idx
    if kind in ("evidence", "audio"):
        e = resolve_evidence(ctx, room_id, rv, key)
        if e is None:
            return False
        if status == "FINISHED" and rv.options.revealAllEvidenceAfterGame:  # 전체 증거 기록 (views/reveal.py 와 같은 조건)
            return True
        return _evidence_viewable(conn, room_id, viewer_player_id, e.id)
    if kind in ("truth", "ending"):
        return status == "FINISHED"
    return False
