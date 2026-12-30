"""이미지 서빙 (계약 §3.5): GET /rooms/{code}/assets/{kind}[/{key}].

인증된 방 참가자에게만, `can_view_asset` 이 True 일 때만 파일을 읽는다. 권한 없음·없는 자산·잘못된 형식은 모두 같은 404.
"""
from contextlib import closing
from pathlib import PurePosixPath

from fastapi import APIRouter, Response

from ..scenario.assets import IMAGE_TYPES, check_asset_ref, read_audio
from ..services.asset_access import KINDS, asset_ref, can_view_asset, locate_asset
from ..services.errors import ApiError
from ..services.refs import resolve_evidence, resolve_hotspot, resolve_portrait, resolve_private_update, resolve_puzzle
from ..services.scenarios import get_pinned_variant, package_dir
from .deps import Authed, Ctx

router = APIRouter()

_IMAGE_TYPES = IMAGE_TYPES


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "찾을 수 없습니다.")


@router.get("/rooms/{code}/assets/{rest:path}", response_model=None)
def get_asset(code: str, rest: str, who: Authed, ctx: Ctx) -> Response:
    parts = rest.split("/")
    if len(parts) > 2 or parts[0] not in KINDS or (len(parts) == 2 and not parts[1]):
        raise _not_found()
    kind, key = parts[0], (parts[1] if len(parts) == 2 else "")
    with closing(ctx.connect()) as conn:
        if not can_view_asset(conn, ctx, who.player_id, who.room_id, asset_ref(kind, key)):
            raise _not_found()
        room = conn.execute("SELECT scenario_id, variant, scenario_hash FROM rooms WHERE id = ?", (who.room_id,)).fetchone()
        player = conn.execute("SELECT character_id FROM players WHERE id = ?", (who.player_id,)).fetchone()
        rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"]) if room else None
        found = locate_asset(rv, kind, key, character_id=player["character_id"] if player else None,
                             resolve_ref=lambda k: resolve_evidence(ctx, who.room_id, rv, k),
                             resolve_pu=lambda role, k: resolve_private_update(ctx, who.room_id, role, k),
                             resolve_char=lambda k: resolve_portrait(ctx, who.room_id, rv, k),
                             resolve_spot=lambda k: resolve_hotspot(ctx, who.room_id, rv, k),
                             resolve_puz=lambda k: resolve_puzzle(ctx, who.room_id, rv, k)) if rv else None
    base = package_dir(ctx, room["scenario_id"]) if room else None
    if found is None or base is None:
        raise _not_found()
    media = "audio/mpeg" if kind == "audio" else _IMAGE_TYPES.get(PurePosixPath(found.rel).suffix.lower())
    if media is None or check_asset_ref(base, found.rel, found.folder, found.label) is not None:
        raise _not_found()
    try:
        path = base / "assets" / found.rel
        data = read_audio(path) if kind == "audio" else path.read_bytes()
    except (OSError, ValueError):
        raise _not_found() from None
    return Response(content=data, media_type=media, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
