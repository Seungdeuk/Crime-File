"""카탈로그 조회. 방은 (scenario_id, variant, scenario_hash) 로 고정된다."""
from pathlib import Path

from ..context import AppContext
from ..scenario.models import ResolvedVariant


def usable_packages(ctx: AppContext):
    pkgs = [p for p in ctx.catalog.packages if p.ok and p.scenario is not None]
    return sorted(pkgs, key=lambda p: (p.scenario.episode, p.scenario.id))


def get_package(ctx: AppContext, scenario_id: str):
    for p in usable_packages(ctx):
        if p.scenario.id == scenario_id:
            return p
    return None


def listed_entries(ctx: AppContext) -> list:
    """공개 목록: 사용할 수 있는 시나리오 + 제작 예정 카드, (에피소드 번호, id) 순. 개발용(episode 0)은 설정을 켜야 보인다."""
    show_dev = ctx.settings.show_dev_episodes
    items = [(p.scenario.episode, p.scenario.id, p) for p in usable_packages(ctx)]
    items += [(a.announcement.episode, a.announcement.id, a) for a in ctx.catalog.announcements if a.ok]
    return [e for episode, _, e in sorted(items, key=lambda x: x[:2]) if show_dev or episode != 0]


def get_announcement(ctx: AppContext, scenario_id: str):
    return next((a for a in ctx.catalog.announcements if a.ok and a.announcement.id == scenario_id), None)


def get_variant(ctx: AppContext, scenario_id: str, players: int) -> ResolvedVariant | None:
    p = get_package(ctx, scenario_id)
    return p.variants.get(players) if p else None


def get_pinned_variant(ctx: AppContext, scenario_id: str, players: int, scenario_hash: str) -> ResolvedVariant | None:
    """방에 고정된 해시와 같은 Variant 만 돌려준다 (파일이 바뀌었거나 없으면 None)."""
    rv = get_variant(ctx, scenario_id, players)
    return rv if rv is not None and rv.hash == scenario_hash else None


def package_dir(ctx: AppContext, scenario_id: str) -> Path | None:
    p = get_package(ctx, scenario_id)
    return p.directory if p else None


def poster_file(ctx: AppContext, pkg) -> tuple[Path, str] | None:
    """`pkg` 는 시나리오 패키지 또는 제작 예정 카드. 공개 포스터 (파일 경로, media type). `assets/public/` 안의 실제 이미지 파일일 때만, 아니면 None."""
    from pathlib import PurePosixPath

    from ..scenario.assets import IMAGE_TYPES, check_asset_ref

    rel = (pkg.scenario if hasattr(pkg, "scenario") else pkg.announcement).poster
    if not rel:
        return None
    media = IMAGE_TYPES.get(PurePosixPath(rel).suffix.lower())
    if media is None or check_asset_ref(pkg.directory, rel, "public", "poster") is not None:
        return None
    return pkg.directory / "assets" / rel, media
