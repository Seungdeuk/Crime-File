"""증거 ref — 방마다 다른 불투명 식별자. (Lead 소유)

시나리오의 증거 ID(`ev-...`)는 제작자가 정하므로 이름이 단서를 암시할 수 있다. 클라이언트에는 이 ref 만 나간다.
ref = "e" + HMAC(SERVER_SECRET, "evref|room_id|evidence_id") 앞 16자 hex. 같은 방·같은 증거면 항상 같고(재접속·재시작 후에도),
다른 방에서는 다르다. 목록 순서도 같은 방식으로 섞어 시나리오 파일의 순서(중요도 암시 가능)가 노출되지 않게 한다.
"""
import hashlib
import hmac
import re
import sqlite3

from ..context import AppContext
from ..scenario.models import ResolvedVariant

_REF_RE = re.compile(r"^e[0-9a-f]{16}\Z")
_PU_RE = re.compile(r"^u[0-9a-f]{16}\Z")
_PORTRAIT_RE = re.compile(r"^c[0-9a-f]{16}\Z")
_SPOT_RE = re.compile(r"^h[0-9a-f]{16}\Z")
_PUZZLE_RE = re.compile(r"^z[0-9a-f]{16}\Z")


def _mac(ctx: AppContext, tag: str, room_id: str, evidence_id: str) -> str:
    return hmac.new(ctx.settings.server_secret, f"{tag}|{room_id}|{evidence_id}".encode(), hashlib.sha256).hexdigest()


def evidence_ref(ctx: AppContext, room_id: str, evidence_id: str) -> str:
    return "e" + _mac(ctx, "evref", room_id, evidence_id)[:16]


def private_update_ref(ctx: AppContext, room_id: str, update_id: str) -> str:
    """개인 정보(privateUpdates) ref: 방별 불투명 값. 시나리오의 원본 ID(`pu-hidden-twist` 등)는 응답·이미지 URL 에 나가지 않는다."""
    return "u" + _mac(ctx, "puref", room_id, update_id)[:16]


def resolve_private_update(ctx: AppContext, room_id: str, role, ref: str):
    """ref -> 그 역할의 PrivateUpdate (없거나 형식이 틀리면 None). 소유자(역할) 확인은 호출자가 role 로 한다."""
    if not isinstance(ref, str) or not _PU_RE.match(ref):
        return None
    for u in role.privateUpdates:
        if hmac.compare_digest(private_update_ref(ctx, room_id, u.id), ref):
            return u
    return None


def portrait_ref(ctx: AppContext, room_id: str, character_id: str) -> str:
    """용의자 초상화 ref: 방별 불투명 값 (캐릭터 ID·파일 경로는 URL 에 나가지 않는다)."""
    return "c" + _mac(ctx, "portref", room_id, character_id)[:16]


def resolve_portrait(ctx: AppContext, room_id: str, rv: ResolvedVariant, ref: str):
    """ref -> 캐스트 캐릭터 (없거나 형식이 틀리면 None)."""
    if not isinstance(ref, str) or not _PORTRAIT_RE.match(ref):
        return None
    for cid in rv.cast:
        if hmac.compare_digest(portrait_ref(ctx, room_id, cid), ref):
            return rv.character(cid)
    return None


def display_order_key(ctx: AppContext, room_id: str, evidence_id: str) -> str:
    """증거를 '발견 순서'가 아닌 곳에서 나열할 때의 방별 고정 섞기 키 (sorted(key=...))."""
    return _mac(ctx, "evord", room_id, evidence_id)


def resolve_evidence(ctx: AppContext, room_id: str, rv: ResolvedVariant, ref: str):
    """ref -> Evidence (없거나 형식이 틀리면 None)."""
    if not isinstance(ref, str) or not _REF_RE.match(ref):
        return None
    for e in rv.evidence:
        if hmac.compare_digest(evidence_ref(ctx, room_id, e.id), ref):
            return e
    return None


def hotspot_ref(ctx: AppContext, room_id: str, location_id: str, hotspot_id: str) -> str:
    """오브젝트 ref: 방별 불투명 값 (작성자의 ID 이름이 응답·URL 에 나가지 않는다)."""
    return "h" + _mac(ctx, "spotref", room_id, f"{location_id}/{hotspot_id}")[:16]


def hotspot_order_key(ctx: AppContext, room_id: str, location_id: str, hotspot_id: str) -> str:
    """오브젝트 목록의 방별 고정 섞기 키."""
    return _mac(ctx, "spotord", room_id, f"{location_id}/{hotspot_id}")


def resolve_hotspot(ctx: AppContext, room_id: str, rv: ResolvedVariant, ref: str):
    """ref -> (Location, Hotspot) (없거나 형식이 틀리면 None)."""
    if not isinstance(ref, str) or not _SPOT_RE.match(ref):
        return None
    for loc in rv.locations:
        for h in loc.hotspots:
            if hmac.compare_digest(hotspot_ref(ctx, room_id, loc.id, h.id), ref):
                return loc, h
    return None


def puzzle_ref(ctx: AppContext, room_id: str, puzzle_id: str) -> str:
    """퍼즐 ref: 방별 불투명 값."""
    return "z" + _mac(ctx, "puzzleref", room_id, puzzle_id)[:16]


def resolve_puzzle(ctx: AppContext, room_id: str, rv: ResolvedVariant, ref: str):
    """ref -> Puzzle (없거나 형식이 틀리면 None)."""
    if not isinstance(ref, str) or not _PUZZLE_RE.match(ref):
        return None
    for z in rv.puzzles:
        if hmac.compare_digest(puzzle_ref(ctx, room_id, z.id), ref):
            return z
    return None


def viewable_evidence_ids(conn: sqlite3.Connection, room_id: str, player_id: str) -> set[str]:
    """이 플레이어가 열람할 수 있는 증거 ID: 본인이 조사한 것 + 공용 증거함."""
    mine = {r[0] for r in conn.execute("SELECT evidence_id FROM investigations WHERE player_id = ? AND room_id = ?", (player_id, room_id))}
    shared = {r[0] for r in conn.execute("SELECT evidence_id FROM shared_evidence WHERE room_id = ?", (room_id,))}
    return mine | shared
