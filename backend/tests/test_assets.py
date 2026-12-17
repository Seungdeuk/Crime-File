import os
from pathlib import Path

import pytest

from app.scenario import assets
from app.scenario.loader import load_package
from tests.conftest import codes, edit_json


def _set_asset(value):
    def f(d):
        for e in d["evidence"]:
            if e["type"] == "image":
                e["content"]["asset"] = value
    return f


@pytest.mark.parametrize("value,code", [
    ("../../../etc/passwd", "ASSET_PATH_INVALID|ASSET_PATH_ESCAPE"),
    ("private/../../secret.png", "ASSET_PATH_INVALID|ASSET_PATH_ESCAPE"),
    ("/etc/passwd", "ASSET_PATH_INVALID"),
    ("C:/Windows/win.ini", "ASSET_PATH_INVALID"),
    ("private\\ep00-photo.png", "ASSET_PATH_INVALID"),
    ("public/ep00-photo.png", "ASSET_WRONG_FOLDER"),
    ("private/없는파일.png", "ASSET_MISSING"),
])
def test_bad_asset_paths(ep00_dir, value, code):
    edit_json(ep00_dir, "variants/5.json", _set_asset(value))
    assert codes(load_package(ep00_dir)) & set(code.split("|"))


def test_asset_ok(ep00_dir):
    assert not codes(load_package(ep00_dir))


def test_no_assets_flag_skips_missing_file(ep00_dir):
    (ep00_dir / "assets" / "private" / "ep00-photo.png").unlink()
    assert "ASSET_MISSING" in codes(load_package(ep00_dir))
    assert not codes(load_package(ep00_dir, check_asset_files=False))


def test_symlink_escape(ep00_dir, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    link = ep00_dir / "assets" / "private" / "link.png"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("심볼릭 링크를 만들 수 없는 환경")
    edit_json(ep00_dir, "variants/5.json", _set_asset("private/link.png"))
    assert "ASSET_PATH_ESCAPE" in codes(load_package(ep00_dir))


# ───────────────────────── 파일 내용·형식·용량 (C-1) ─────────────────────────

_PNG = (Path(__file__).resolve().parents[1] / "scenarios/ep00-lost-trophy/assets/private/ep00-photo.png").read_bytes()


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + (len(payload) + 2).to_bytes(2, "big") + payload


# 구조만 갖춘 JPEG (EXIF 안에 썸네일의 EOI 가 들어 있다)
_JPEG_HEAD = b"\xff\xd8" + _segment(0xE1, b"Exif\0\0\xff\xd8thumb\xff\xd9") + _segment(0xDA, b"\x01\x01\x00\x00\x3f\x00")
_JPEG = _JPEG_HEAD + b"\x12\xff\x00\x34" * 8 + b"\xff\xd9"
_WEBP = b"RIFF" + (4 + 40).to_bytes(4, "little") + b"WEBP" + b"x" * 40


def _load_with(ep00_dir, name: str, data: bytes, **kw):
    (ep00_dir / "assets" / "private" / name).write_bytes(data)
    edit_json(ep00_dir, "variants/5.json", _set_asset(f"private/{name}"))
    return load_package(ep00_dir, **kw)


def _asset_codes(pkg, level="error"):
    return {i.code for i in pkg.issues if i.level == level and i.code.startswith("ASSET_")}


@pytest.mark.parametrize("name,data", [
    ("a.png", _PNG), ("a.PNG", _PNG), ("a.png", _PNG + b"trailing"), ("a.jpg", _JPEG), ("a.jpeg", _JPEG),
    ("a.jpg", _JPEG + b"\0motion-photo-data" * 20), ("a.webp", _WEBP), ("a.webp", _WEBP + b"\0"),
])
def test_complete_images_pass(ep00_dir, name, data):
    pkg = _load_with(ep00_dir, name, data)
    assert pkg.ok and not _asset_codes(pkg) and not _asset_codes(pkg, "warning"), [i.format() for i in pkg.issues]


@pytest.mark.parametrize("name,data,code", [
    ("a.png", b"", "ASSET_EMPTY"),
    ("a.png", b"<html>not an image</html>", "ASSET_SIGNATURE_MISMATCH"),
    ("a.png", _JPEG, "ASSET_SIGNATURE_MISMATCH"),
    ("a.jpg", _PNG, "ASSET_SIGNATURE_MISMATCH"),
    ("a.webp", b"RIFF\x04\0\0\0WAVE", "ASSET_SIGNATURE_MISMATCH"),
    ("a.png", _PNG[:len(_PNG) // 2], "ASSET_TRUNCATED"),
    ("a.png", _PNG[:-4], "ASSET_TRUNCATED"),
    ("a.jpg", _JPEG[:-2], "ASSET_TRUNCATED"),
    ("a.jpg", _JPEG_HEAD[:20], "ASSET_TRUNCATED"),
    ("a.webp", _WEBP[:-1], "ASSET_TRUNCATED"),
    ("a.gif", b"GIF89a", "ASSET_TYPE_UNSUPPORTED"),
    ("a.svg", b"<svg/>", "ASSET_TYPE_UNSUPPORTED"),
])
def test_unusable_images_are_errors(ep00_dir, name, data, code):
    pkg = _load_with(ep00_dir, name, data)
    assert not pkg.ok and _asset_codes(pkg) == {code}, [i.format() for i in pkg.issues]
    assert all(name not in i.message for i in pkg.issues)


@pytest.mark.parametrize("size,errors,warnings", [
    (assets.ASSET_WARN_BYTES, set(), set()),
    (assets.ASSET_WARN_BYTES + 1, set(), {"ASSET_LARGE"}),
    (assets.ASSET_MAX_BYTES, set(), {"ASSET_LARGE"}),
    (assets.ASSET_MAX_BYTES + 1, {"ASSET_TOO_LARGE"}, set()),
])
def test_size_limits(ep00_dir, size, errors, warnings):
    pkg = _load_with(ep00_dir, "a.png", _PNG + b"\0" * (size - len(_PNG)))
    assert (_asset_codes(pkg), _asset_codes(pkg, "warning")) == (errors, warnings)


def test_no_assets_option_skips_content_but_not_type(ep00_dir):
    assert _load_with(ep00_dir, "a.png", b"", check_asset_files=False).ok
    pkg = _load_with(ep00_dir, "a.gif", b"GIF89a", check_asset_files=False)
    assert _asset_codes(pkg) == {"ASSET_TYPE_UNSUPPORTED"}
