"""자산 경로 검증 — 경로 탈출 방지와 공개/비공개 폴더 규칙.

자산 경로는 모두 시나리오 폴더의 `assets/` 기준 상대경로다.
- 공개 자산 → `public/` 아래: 포스터·피해자 초상화·브리핑 이미지·현장 배치도·장소 미리보기·라운드 이미지·캐릭터 초상화
- 비공개 자산 → `private/` 아래 (인증된 API로만, 접근 조건을 만족한 참가자에게만): 장소 상세·증거·개인 정보(privateUpdates)·진상·엔딩 이미지
- `imageAlt` 의 키는 **같은 파일에 선언된 이미지 경로**여야 한다 (scenario.json 의 alt 는 scenario.json 의 이미지, variants/N.json 은 그 파일의 이미지).
- 확장자는 서버가 서빙하는 형식(`IMAGE_TYPES`)만. 파일이 있으면 내용도 본다: 0바이트, 확장자와 다른 서명, 잘린 파일, 크기 상한.
  이미지를 디코딩하지는 않는다 (끝 표식·길이만 확인하므로 픽셀 데이터가 깨진 파일까지 잡지는 못한다).
"""
from dataclasses import replace
from pathlib import Path, PurePosixPath

from .issues import Issue, error, warning
from .lint import info
from .models import ResolvedVariant, Scenario, Variant


# 서빙 형식의 단일 정의: 자산 API·포스터 API 와 검증기가 함께 쓴다
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
ASSET_WARN_BYTES = 5 * 1024 * 1024
ASSET_MAX_BYTES = 25 * 1024 * 1024
AUDIO_MAX_BYTES = 5 * 1024 * 1024
# 작성 목표 (넘어도 오류·경고가 아니다. 글자를 읽어야 하는 문서 이미지는 예외 가능)
IMAGE_TARGET_BYTES = 400 * 1024
IMAGE_TARGET_EDGE = 2048

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_SIGNATURES = {
    "image/png": lambda head: head.startswith(_PNG_MAGIC),
    "image/jpeg": lambda head: head.startswith(b"\xff\xd8\xff"),
    "image/webp": lambda head: head[:4] == b"RIFF" and head[8:12] == b"WEBP",
}


def _mp3_frames(data: bytes) -> bool:
    """ID3v2 머리 뒤 MPEG Layer III 프레임 길이를 끝까지 확인한다. 음질 판정은 하지 않는다."""
    pos = count = 0
    if data.startswith(b"ID3"):
        if len(data) < 10 or data[3] not in (2, 3, 4) or any(b > 127 for b in data[6:10]):
            return False
        pos = 10 + sum(b << (7 * i) for i, b in enumerate(reversed(data[6:10])))
        if data[3] == 4 and data[5] & 0x10:
            pos += 10
    while pos + 4 <= len(data):
        a, b, c, _ = data[pos:pos+4]
        ver, rate, freq = (b >> 3) & 3, c >> 4, (c >> 2) & 3
        if a != 255 or b & 0xE6 != 0xE2 or ver == 1 or rate in (0, 15) or freq == 3:
            return False
        hz = (44100, 48000, 32000)[freq] // {3: 1, 2: 2, 0: 4}[ver]
        kbps = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320) if ver == 3
                else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))[rate]
        pos += (144000 if ver == 3 else 72000) * kbps // hz + ((c >> 1) & 1)
        count += 1
    return count >= 2 and pos == len(data)


def read_audio(path: Path) -> bytes:
    if path.suffix.lower() != ".mp3" or path.stat().st_size > AUDIO_MAX_BYTES:
        raise ValueError("MP3 extension or size")
    with path.open("rb") as f:
        data = f.read(AUDIO_MAX_BYTES + 1)
    if len(data) > AUDIO_MAX_BYTES or not _mp3_frames(data):
        raise ValueError("MP3 data")
    return data


def _png_complete(f, size: int) -> bool:
    """청크 길이를 따라가 IEND 까지 파일 안에 있는지 본다 (IEND 뒤에 덧붙은 데이터는 허용)."""
    pos = len(_PNG_MAGIC)
    while pos + 12 <= size:
        f.seek(pos)
        head = f.read(8)
        pos += 12 + int.from_bytes(head[:4], "big")
        if head[4:] == b"IEND":
            return pos <= size
    return False


def _jpeg_complete(data: bytes) -> bool:
    """첫 스캔(SOS) 뒤에 EOI 가 있는지 본다.

    EOI 가 파일 끝인지는 보지 않는다(휴대폰 사진은 뒤에 데이터를 덧붙인다). 머리 구간은 길이대로 건너뛰므로
    EXIF 썸네일의 EOI 에 속지 않는다. 구조가 예상과 다르면 EOI 존재만 확인한다(정상 파일을 거부하지 않기 위해).
    """
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker == 0xFF:  # 채움 바이트
            pos += 1
        elif marker == 0x01 or 0xD0 <= marker <= 0xD8:
            pos += 2
        elif marker == 0xD9:
            return False  # 그림 데이터 없이 끝남
        else:
            end = pos + 2 + int.from_bytes(data[pos + 2:pos + 4], "big")
            if end > len(data):
                return False
            if marker == 0xDA:
                return data.find(b"\xff\xd9", end) >= 0
            pos = end
    else:
        return False
    return data.find(b"\xff\xd9", pos) >= 0


def image_size(path: Path) -> tuple[int, int] | None:
    """PNG·JPEG·WebP 머리에서 (가로, 세로)를 읽는다. 알 수 없으면 None."""
    with path.open("rb") as f:
        data = f.read(512 * 1024)
    if data.startswith(_PNG_MAGIC) and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        kind = data[12:16]
        if kind == b"VP8X":
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if kind == b"VP8 ":
            return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
        if kind == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
        return None
    if data.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 9 <= len(data) and data[pos] == 0xFF:
            marker = data[pos + 1]
            if marker == 0xFF:
                pos += 1
                continue
            if marker == 0x01 or 0xD0 <= marker <= 0xD8:
                pos += 2
                continue
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(data[pos + 7:pos + 9], "big"), int.from_bytes(data[pos + 5:pos + 7], "big")
            pos += 2 + int.from_bytes(data[pos + 2:pos + 4], "big")
    return None


def check_image_file(path: Path, label: str) -> list[Issue]:
    """존재하는 자산 파일의 내용·용량 검사. 메시지에는 파일 내용·이름을 넣지 않는다."""
    media = IMAGE_TYPES.get(path.suffix.lower())
    if media is None:  # 확장자 오류는 check_assets 가 따로 낸다
        return []
    try:
        size = path.stat().st_size
        if size == 0:
            return [error("ASSET_EMPTY", label, "이미지 파일이 비어 있습니다 (0바이트).")]
        if size > ASSET_MAX_BYTES:
            return [error("ASSET_TOO_LARGE", label, f"이미지 파일이 {ASSET_MAX_BYTES // 1048576} MiB 를 넘습니다.")]
        with path.open("rb") as f:
            if not _SIGNATURES[media](f.read(12)):
                return [error("ASSET_SIGNATURE_MISMATCH", label, "파일 내용이 확장자의 이미지 형식이 아닙니다.")]
            if media == "image/png":
                complete = _png_complete(f, size)
            elif media == "image/jpeg":
                f.seek(0)
                complete = _jpeg_complete(f.read())
            else:
                f.seek(4)
                complete = int.from_bytes(f.read(4), "little") + 8 <= size
    except OSError:
        return [error("ASSET_UNREADABLE", label, "이미지 파일을 읽을 수 없습니다.")]
    if not complete:
        return [error("ASSET_TRUNCATED", label, "이미지 파일이 중간에 잘렸습니다.")]
    if size > ASSET_WARN_BYTES:
        return [warning("ASSET_LARGE", label, f"이미지 파일이 {ASSET_WARN_BYTES // 1048576} MiB 를 넘습니다. 긴 변 2048px 안팎의 JPG/WebP 를 권장합니다.")]
    try:
        dims = image_size(path)
    except OSError:
        dims = None
    if size > IMAGE_TARGET_BYTES or (dims and max(dims) > IMAGE_TARGET_EDGE):
        return [info("IMAGE_ABOVE_TARGET", label, f"이미지가 작성 목표(긴 변 {IMAGE_TARGET_EDGE}px, {IMAGE_TARGET_BYTES // 1024}KB 이하)를 넘습니다. 글자를 읽어야 하는 문서라면 그대로 두어도 됩니다.")]
    return []


def check_asset_ref(base_dir: Path, rel: str, kind: str, path_label: str, *, must_exist: bool = True) -> Issue | None:
    """rel 이 `assets/<kind>/` 안의 실제 파일을 가리키는지 검사한다. 문제가 없으면 None."""
    if not rel or rel != rel.strip():
        return error("ASSET_PATH_INVALID", path_label, "자산 경로가 비어 있거나 공백으로 시작/끝납니다.")
    if "\\" in rel or rel.startswith("/") or ":" in rel or "\0" in rel:
        return error("ASSET_PATH_INVALID", path_label, "자산 경로는 `/`로 구분한 상대경로여야 합니다 (절대경로·드라이브·역슬래시 불가).")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in rel) or rel.endswith((".", " ")):
        return error("ASSET_PATH_INVALID", path_label, "자산 경로에 제어 문자나 끝 `.`/공백을 쓸 수 없습니다.")
    parts = PurePosixPath(rel).parts
    if ".." in parts or "." in parts:
        return error("ASSET_PATH_ESCAPE", path_label, "자산 경로에 `..` 또는 `.` 를 쓸 수 없습니다.")
    if PurePosixPath(rel).as_posix() != rel:
        return error("ASSET_PATH_INVALID", path_label, "자산 경로는 `//`, `./`, 끝 `/` 없는 정규형이어야 합니다.")
    if len(parts) < 2 or parts[0] != kind:
        return error("ASSET_WRONG_FOLDER", path_label, f"이 자산은 `assets/{kind}/` 아래에 있어야 합니다.")
    allowed_root = (base_dir / "assets" / kind).resolve()
    target = (base_dir / "assets" / rel)
    try:
        resolved = target.resolve()
    except OSError:
        return error("ASSET_PATH_INVALID", path_label, "자산 경로를 해석할 수 없습니다.")
    if not resolved.is_relative_to(allowed_root):
        return error("ASSET_PATH_ESCAPE", path_label, f"자산이 `assets/{kind}/` 밖을 가리킵니다 (심볼릭 링크 포함).")
    if must_exist:
        if not resolved.is_file():
            return error("ASSET_MISSING", path_label, "자산 파일이 없습니다.")
        # 대소문자 무시 파일시스템(Windows/macOS)에서 통과해도 Linux 컨테이너에서는 실패하는 경로를 막는다
        if resolved.relative_to(allowed_root).as_posix() != "/".join(parts[1:]):
            return error("ASSET_PATH_INVALID", path_label, "대소문자가 실제 파일 이름과 다릅니다.")
    return None


def scenario_images(scenario: Scenario) -> list[tuple[str, str, str]]:
    """scenario.json 이 선언한 이미지: (경로, 폴더 종류, 라벨)."""
    out: list[tuple[str, str, str]] = []
    for key in ("poster", "victimPortrait", "briefingImage", "siteMap"):
        v = getattr(scenario, key)
        if v:
            out.append((v, "public", f"scenario.json:{key}"))
    for loc in scenario.locations:
        if loc.image:
            out.append((loc.image, "public", f"scenario.json:locations({loc.id}).image"))
        if loc.detailImage:
            out.append((loc.detailImage, "private", f"scenario.json:locations({loc.id}).detailImage"))
        for h in loc.hotspots:
            if h.zoomImage:
                out.append((h.zoomImage, "private", f"scenario.json:locations({loc.id}).hotspots({h.id}).zoomImage"))
    for r in scenario.rounds:
        if r.image:
            out.append((r.image, "public", f"scenario.json:rounds({r.id}).image"))
    for c in scenario.characters:
        if c.portrait:
            out.append((c.portrait, "public", f"scenario.json:characters({c.id}).portrait"))
    return out


def variant_images(variant: Variant, prefix: str) -> list[tuple[str, str, str]]:
    """variants/N.json 이 선언한 이미지: (경로, 폴더 종류, 라벨)."""
    out: list[tuple[str, str, str]] = []
    for cid, patch in variant.characterPatches.items():
        if patch.portrait:
            out.append((patch.portrait, "public", f"{prefix}:characterPatches.{cid}.portrait"))
    for e in variant.evidence:
        if e.type == "image":
            out.append((e.content.asset, "private", f"{prefix}:evidence({e.id}).content.asset"))
    for cid, role in variant.roles.items():
        for u in role.privateUpdates:
            if u.image:
                out.append((u.image, "private", f"{prefix}:roles.{cid}.privateUpdates({u.id}).image"))
    for z in variant.puzzles:
        if z.image:
            out.append((z.image, "private", f"{prefix}:puzzles({z.id}).image"))
    sol = variant.solution
    if sol.truthImage:
        out.append((sol.truthImage, "private", f"{prefix}:solution.truthImage"))
    for cid, path in sol.endingImages.items():
        out.append((path, "private", f"{prefix}:solution.endingImages.{cid}"))
    return out


def check_image_alt(images: list[tuple[str, str, str]], alt: dict[str, str], prefix: str) -> list[Issue]:
    """imageAlt 의 키는 같은 파일에 선언된 이미지여야 한다(오류). 선언된 이미지에 alt 가 없으면 info."""
    issues: list[Issue] = []
    declared = {path for path, _, _ in images}
    for key in alt:
        if key not in declared:
            issues.append(error("IMAGE_ALT_UNKNOWN_PATH", f"{prefix}:imageAlt", "imageAlt 의 키가 이 파일에 선언된 이미지 경로가 아닙니다 (경로는 대소문자까지 정확히 같아야 합니다)."))
    reported: set[str] = set()
    for path, _, label in images:
        if path not in alt and path not in reported:
            reported.add(path)
            issues.append(info("IMAGE_NO_ALT", label, "이 이미지에 imageAlt(대체 텍스트)가 없습니다. 화면 읽기·로딩 실패 시 표시되므로 권장합니다."))
    return issues


def check_assets(base_dir: Path, scenario: Scenario, resolved: dict[int, ResolvedVariant], *, must_exist: bool = True) -> list[Issue]:
    """resolved 의 Variant 이미지 + scenario.json 의 이미지 경로를 폴더 규칙·정규형·존재 여부로 검사한다."""
    issues: list[Issue] = []
    checked: dict[str, list[Issue]] = {}  # 여러 Variant 가 같은 파일을 쓰면 한 번만 읽는다

    def check(rel: str, kind: str, label: str) -> None:
        bad = check_asset_ref(base_dir, rel, kind, label, must_exist=must_exist)
        if bad:
            issues.append(bad)
            return
        if PurePosixPath(rel).suffix.lower() not in IMAGE_TYPES:  # 경로 규칙이므로 파일 검사를 생략해도 본다
            issues.append(error("ASSET_TYPE_UNSUPPORTED", label, "지원하지 않는 이미지 형식입니다 (.png .jpg .jpeg .webp 만)."))
            return
        if not must_exist:
            return
        if rel not in checked:
            checked[rel] = check_image_file(base_dir / "assets" / rel, label)
        issues.extend(replace(i, path=label) for i in checked[rel])

    for path, kind, label in scenario_images(scenario):
        # 캐릭터 초상화는 Variant 별로 병합 결과를 아래에서 검사하므로 여기서는 건너뛴다 (기존 라벨 유지)
        if label.startswith("scenario.json:characters("):
            continue
        check(path, kind, label)
    for n, rv in sorted(resolved.items()):
        prefix = f"variants/{n}.json"
        for c in rv.characters:
            if c.portrait:
                check(c.portrait, "public", f"{prefix}:characters({c.id}).portrait")
        for e in rv.evidence:
            if e.type == "image":
                check(e.content.asset, "private", f"{prefix}:evidence({e.id}).content.asset")
                if e.content.audio:
                    rel = e.content.audio
                    label = f"{prefix}:evidence({e.id}).content.audio"
                    problem = check_asset_ref(base_dir, rel, "private", label, must_exist=must_exist)
                    if problem:
                        issues.append(problem)
                    elif PurePosixPath(rel).suffix.lower() != ".mp3":
                        issues.append(error("ASSET_TYPE_UNSUPPORTED", label, "음성 증거에는 MP3만 사용할 수 있습니다."))
                    elif must_exist:
                        try:
                            read_audio(base_dir / "assets" / rel)
                        except (OSError, ValueError):
                            issues.append(error("AUDIO_INVALID", label, "음성 파일을 읽을 수 없거나 올바른 5 MiB 이하 MP3가 아닙니다."))
        for c in rv.characters:
            for u in c.role.privateUpdates:
                if u.image:
                    check(u.image, "private", f"{prefix}:roles.{c.id}.privateUpdates({u.id}).image")
        for z in rv.puzzles:
            if z.image:
                check(z.image, "private", f"{prefix}:puzzles({z.id}).image")
        sol = rv.solution
        if sol.truthImage:
            check(sol.truthImage, "private", f"{prefix}:solution.truthImage")
        for cid, path in sol.endingImages.items():
            check(path, "private", f"{prefix}:solution.endingImages.{cid}")
    return issues
