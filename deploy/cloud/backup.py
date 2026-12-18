"""CRIME FILE 온라인 백업과 별도 폴더 복구. 백업은 서버 키를 포함하므로 비공개로 보관한다."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
import unicodedata
import uuid


NAME = re.compile(r"crimefile-cloud-\d{8}T\d{12}Z-[0-9a-f]{32}\.tar\.gz")
DB, KEY, CASES = "rooms.db", "server_secret.txt", "scenarios"
INDEX = "manifest.json"


def require(ok):
    if not ok:
        raise ValueError("백업 안전 검사 실패")


def link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def checked(path):
    """명령행의 경로와 상위 디렉터리를 검사한 뒤 절대 경로로 고정한다."""
    path = Path(path).absolute()
    require(".." not in path.parts)
    for item in (*reversed(path.parents), path):
        if os.path.lexists(item):
            require(not link(item))
    return path.resolve()


def snapshot(db, out):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(out)) as dst:
        src.backup(dst, pages=256)
        require(dst.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",))


def validate(root):
    require(len((root / KEY).read_bytes().strip()) >= 32)
    cases = root / CASES
    require((cases / "scenario.json").is_file() or any(cases.glob("*/scenario.json")))
    with closing(sqlite3.connect((root / DB).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        require(db.execute("PRAGMA foreign_key_check").fetchone() is None)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require({"rooms", "players"} <= tables)


def copy_cases(src, dst, dest, *, top=True):
    require(not dest.is_relative_to(src))
    dst.mkdir(mode=0o700)
    for f in sorted(src.iterdir()):
        if link(f):
            # Windows에서 등록한 패키지의 최상위 정션만 실제 디렉터리로 가져온다.
            require(top and os.name == "nt" and f.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT)
            target = f.resolve(strict=True)
            require((target / "scenario.json").is_file() and not src.is_relative_to(target))
            copy_cases(target, dst / f.name, dest, top=False)
        elif f.is_dir():
            copy_cases(f, dst / f.name, dest, top=False)
        else:
            require(f.is_file() and f.stat().st_nlink == 1)
            shutil.copyfile(f, dst / f.name)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pack(root, archive):
    entries = {}
    with tarfile.open(archive, "x:gz", dereference=True) as tar:
        for path in sorted(root.rglob("*")):
            name = path.relative_to(root).as_posix()
            entries[name] = None if path.is_dir() else digest(path)
            tar.add(path, arcname=name, recursive=False)
        (root / INDEX).write_text(json.dumps({"version": 1, "entries": entries}), encoding="utf8")
        tar.add(root / INDEX, arcname=INDEX)
    archive.chmod(0o600)
    with archive.open("rb+") as f:
        os.fsync(f.fileno())


def safe_parts(name):
    parts = name.split("/")
    require(name in (DB, KEY, INDEX) or parts[0] == CASES)
    for part in parts:
        require(part and part.rstrip(". ") == part and not PureWindowsPath(part).is_reserved())
        require(not re.search(r'[<>:"\\|?*\x00-\x1f]', part))
    return parts


def unpack(archive, root):
    """허용한 일반 파일과 폴더만 직접 생성한다. tar의 소유자·권한·링크는 적용하지 않는다."""
    root.mkdir(mode=0o700)
    entries = {}
    seen = set()
    with gzip.open(archive, "rb") as stream:
        with tarfile.open(fileobj=stream, mode="r:") as tar:
            for member in tar:
                name = member.name
                parts = safe_parts(name)
                canonical = unicodedata.normalize("NFC", name).casefold()
                require(canonical not in seen)
                seen.add(canonical)
                path = root.joinpath(*parts)
                if member.isdir():
                    require(parts[0] == CASES)
                    path.mkdir(mode=0o700)
                    entries[name] = None
                    continue
                require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not member.issparse())
                require(member.size < shutil.disk_usage(root).free)
                with tar.extractfile(member) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                path.chmod(0o600)
                if name != INDEX:
                    entries[name] = digest(path)
        # tar 종료 표식 뒤까지 읽어 압축 스트림의 CRC와 길이도 검사한다.
        while tail := stream.read(65536):
            require(not tail.strip(b"\0"))
    manifest = json.loads((root / INDEX).read_text("utf8"))
    require(manifest == {"version": 1, "entries": entries})
    (root / INDEX).unlink()
    validate(root)


def create(db, scenarios, secret, dest, keep=None):
    require(keep is None or keep >= 1)
    db, scenarios, secret, dest = map(checked, (db, scenarios, secret, dest))
    require(db.is_file() and secret.is_file() and scenarios.is_dir())
    require(not dest.is_relative_to(scenarios) and not db.is_relative_to(scenarios)
            and not secret.is_relative_to(scenarios) and not db.samefile(secret))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    final = dest / f"crimefile-cloud-{stamp}-{uuid.uuid4().hex}.tar.gz"
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest) as tmp:
        root = Path(tmp) / "snapshot"
        root.mkdir(mode=0o700)
        snapshot(db, root / DB)
        shutil.copyfile(secret, root / KEY)
        copy_cases(scenarios, root / CASES, dest)
        archive = Path(tmp) / "snapshot.tar.gz"
        pack(root, archive)
        unpack(archive, Path(tmp) / "check")
        os.link(archive, final)  # 완성한 파일만 게시하며 기존 이름은 덮어쓰지 않는다.
    if keep is not None:
        older = sorted(p for p in dest.iterdir() if NAME.fullmatch(p.name) and p.name < final.name
                       and not link(p) and p.is_file() and p not in (db, secret))
        for old in older[:max(0, len(older) - keep + 1)]:
            old.unlink()
    return final


def restore(archive, dest):
    archive, dest = checked(archive), checked(dest)
    require(archive.is_file() and not os.path.lexists(dest))
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        recovered = Path(tmp) / "restore"
        unpack(archive, recovered)
        require(not os.path.lexists(dest))
        recovered.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    make = actions.add_parser("create")
    make.set_defaults(action=create)
    for key in ("db", "scenarios", "secret", "dest"):
        make.add_argument("--" + key, required=True, type=Path)
    make.add_argument("--keep", type=int)
    read = actions.add_parser("restore")
    read.set_defaults(action=restore)
    read.add_argument("--archive", required=True, type=Path)
    read.add_argument("--dest", required=True, type=Path)
    opts = vars(parser.parse_args())
    action = opts.pop("action")
    os.umask(0o077)
    try:
        result = action(**opts)
    except Exception as exc:
        print(f"백업 또는 복구 실패 ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
