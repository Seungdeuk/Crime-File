"""시나리오 패키지(폴더) 로더.

폴더 구조
    <id>/scenario.json
    <id>/variants/4.json, 5.json, 6.json     (supportedPlayers 와 정확히 일치)
    <id>/assets/public/..., assets/private/...

제작 예정 카드: `scenario.json` 이 없는 폴더의 `<id>/announcement.json` (+ 선택 `assets/public/` 포스터).
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from .assets import check_asset_ref, check_assets, check_image_alt, check_image_file, IMAGE_TYPES, scenario_images, variant_images
from .checks import check_resolved, check_scenario
from .issues import Issue, error, has_errors, warning
from .lint import lint_resolved
from .models import Announcement, ResolvedVariant, Scenario, SUPPORTED_PLAYER_COUNTS, Variant
from .resolve import resolve_variant, validation_issues


@dataclass
class Package:
    directory: Path
    scenario: Scenario | None = None
    variants: dict[int, ResolvedVariant] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)  # 오류·경고 (info 는 infos 에 따로 담는다)
    infos: list[Issue] = field(default_factory=list)  # 정보 수준 항목 (CLI 는 --info 일 때만 출력)

    @property
    def ok(self) -> bool:
        return self.scenario is not None and not has_errors(self.issues)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "warning"]


def _read_json(path: Path, label: str, issues: list[Issue]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        issues.append(error("FILE_MISSING", label, "파일이 없습니다."))
    except UnicodeDecodeError:
        issues.append(error("FILE_ENCODING", label, "UTF-8 인코딩이어야 합니다."))
    except json.JSONDecodeError as e:
        issues.append(error("JSON_INVALID", label, f"JSON 문법 오류 (줄 {e.lineno}, 열 {e.colno}): {e.msg}"))
    return None


def _split_infos(pkg: Package) -> None:
    """info 항목은 ok·오류·경고 집계에 영향을 주지 않도록 pkg.infos 로 따로 모은다."""
    pkg.infos = [i for i in pkg.issues if i.level == "info"]
    pkg.issues[:] = [i for i in pkg.issues if i.level != "info"]


def load_package(directory: Path, *, check_asset_files: bool = True, lint: bool = True) -> Package:
    pkg = Package(directory=directory)
    issues = pkg.issues

    raw = _read_json(directory / "scenario.json", "scenario.json", issues)
    if raw is None:
        return pkg
    try:
        scenario = Scenario.model_validate(raw)
    except ValidationError as exc:
        issues.extend(validation_issues(exc, "scenario.json"))
        return pkg
    pkg.scenario = scenario

    issues.extend(check_scenario(scenario))
    if lint and scenario.id != directory.name:
        issues.append(warning("LINT_DIR_NAME", "scenario.json:id", "시나리오 id 와 폴더 이름이 다릅니다."))
    if has_errors(issues):
        _split_infos(pkg)
        return pkg  # 공통 정의가 깨졌으면 Variant 는 신뢰할 수 없으므로 중단

    # imageAlt 키 검사는 공통 정의 오류와 별개로 한다 (여기서의 오류가 Variant·자산 경로 검사를 막지 않도록 조기 종료 이후에 수행)
    issues.extend(check_image_alt(scenario_images(scenario), scenario.imageAlt, "scenario.json"))

    # ── Variant 파일 찾기 ──
    vdir = directory / "variants"
    files: dict[int, Path] = {}
    if vdir.is_dir():
        for f in sorted(vdir.glob("*.json")):
            if re.fullmatch(r"[1-9][0-9]*", f.stem):
                files[int(f.stem)] = f
            else:
                issues.append(error("VARIANT_FILE_NAME", f"variants/{f.name}", "파일 이름은 `<인원>.json` 형식이어야 합니다 (예: 5.json)."))
    for n in scenario.supportedPlayers:
        if n not in files:
            issues.append(error("VARIANT_FILE_MISSING", f"variants/{n}.json", f"supportedPlayers 에 {n}이 있지만 Variant 파일이 없습니다."))
    for n in files:
        if n not in scenario.supportedPlayers:
            issues.append(error("VARIANT_NOT_SUPPORTED", f"variants/{n}.json", f"supportedPlayers 에 {n}이 없는데 Variant 파일이 있습니다."))

    # ── 각 Variant: 파싱 → 병합 → 병합 결과 검증 ──
    for n in sorted(files):
        if n not in scenario.supportedPlayers:
            continue
        label = f"variants/{n}.json"
        vraw = _read_json(files[n], label, issues)
        if vraw is None:
            continue
        try:
            variant = Variant.model_validate(vraw)
        except ValidationError as exc:
            issues.extend(validation_issues(exc, label))
            continue
        if variant.players != n:
            issues.append(error("VARIANT_PLAYERS_MISMATCH", f"{label}:players", f"파일 이름은 {n}인데 players 는 {variant.players}입니다."))
            continue
        rv, rissues = resolve_variant(scenario, variant, label)
        issues.extend(rissues)
        if rv is None:
            continue
        issues.extend(check_image_alt(variant_images(variant, label), variant.imageAlt, label))
        issues.extend(check_resolved(rv, label, check_round_rules=bool(variant.roundPatches)))
        if lint:
            issues.extend(lint_resolved(rv, label))
        pkg.variants[n] = rv

    # 파일 존재 검사만 선택 사항이고, 경로 규칙(탈출·폴더 구분)은 항상 검사한다
    issues.extend(check_assets(directory, scenario, pkg.variants, must_exist=check_asset_files))
    _split_infos(pkg)
    return pkg


def discover(root: Path) -> list[Path]:
    """root 자체가 시나리오 폴더이면 [root], 아니면 root 아래 시나리오 폴더들."""
    if (root / "scenario.json").is_file():
        return [root]
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "scenario.json").is_file())


@dataclass
class AnnouncementPackage:
    directory: Path
    announcement: Announcement | None = None
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.announcement is not None and not has_errors(self.issues)


def load_announcement(directory: Path) -> AnnouncementPackage:
    pkg = AnnouncementPackage(directory=directory)
    label = "announcement.json"
    try:
        raw = _read_json(directory / label, label, pkg.issues)
        if raw is None:
            if not pkg.issues:
                pkg.issues.append(error("SCHEMA", label, "객체여야 합니다."))
            return pkg
        a = Announcement.model_validate(raw)
    except ValidationError as exc:
        pkg.issues.extend(validation_issues(exc, label))
        return pkg
    except OSError:
        pkg.issues.append(error("FILE_MISSING", label, "파일을 읽을 수 없습니다."))
        return pkg
    pkg.announcement = a
    if a.estimatedMinutes and a.estimatedMinutes.max < a.estimatedMinutes.min:
        pkg.issues.append(error("MINUTES_RANGE", f"{label}:estimatedMinutes", "max 가 min 보다 작습니다."))
    sp = a.supportedPlayers
    if len(set(sp)) != len(sp) or any(n not in SUPPORTED_PLAYER_COUNTS for n in sp):
        pkg.issues.append(error("SUPPORTED_PLAYERS_INVALID", f"{label}:supportedPlayers", "4·5·6 중 중복 없이 골라야 합니다."))
    if a.poster is not None:
        where = f"{label}:poster"
        bad = check_asset_ref(directory, a.poster, "public", where)
        if bad:
            pkg.issues.append(bad)
        elif Path(a.poster).suffix.lower() not in IMAGE_TYPES:
            pkg.issues.append(error("ASSET_TYPE_UNSUPPORTED", where, "지원하지 않는 이미지 형식입니다 (.png .jpg .jpeg .webp 만)."))
        else:
            pkg.issues.extend(i for i in check_image_file(directory / "assets" / a.poster, where) if i.level != "info")
    return pkg


def discover_announcements(root: Path) -> list[Path]:
    """`announcement.json` 이 있고 `scenario.json` 이 없는 폴더."""
    def is_card(d: Path) -> bool:
        return (d / "announcement.json").is_file() and not (d / "scenario.json").exists()

    if is_card(root):
        return [root]
    if (root / "scenario.json").is_file() or not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and is_card(p))


@dataclass
class Catalog:
    packages: list[Package] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)  # 패키지 사이의 문제 (예: ID 중복)
    announcements: list[AnnouncementPackage] = field(default_factory=list)  # 제작 예정 (같은 ID 의 시나리오가 있으면 뺀다)

    @property
    def ok(self) -> bool:
        return not has_errors(self.issues) and all(p.ok for p in [*self.packages, *self.announcements])

    def by_id(self, scenario_id: str) -> Package | None:
        for p in self.packages:
            if p.scenario and p.scenario.id == scenario_id:
                return p
        return None


def load_catalog(roots: list[Path], **kw) -> Catalog:
    cat = Catalog()
    seen: dict[str, Path] = {}
    for root in roots:
        for d in discover(root):
            pkg = load_package(d, **kw)
            cat.packages.append(pkg)
            if pkg.scenario:
                sid = pkg.scenario.id
                if sid in seen:
                    cat.issues.append(error("DUP_SCENARIO_ID", sid, "같은 시나리오 ID 가 여러 경로에 있습니다. 한 곳만 남기세요."))
                seen[sid] = d
    # 시나리오 폴더가 있으면(검증에 실패했어도) 같은 ID 의 제작 예정 카드는 무시한다
    taken = {p.scenario.id if p.scenario else p.directory.name for p in cat.packages}
    cards: set[str] = set()
    for root in roots:
        for d in discover_announcements(root):
            card = load_announcement(d)
            aid = card.announcement.id if card.announcement else d.name
            if aid in taken:
                continue
            if card.ok:
                if aid in cards:
                    cat.issues.append(error("DUP_SCENARIO_ID", aid, "같은 ID 의 제작 예정 카드가 여러 경로에 있습니다. 한 곳만 남기세요."))
                    continue
                cards.add(aid)
            cat.announcements.append(card)
    return cat
