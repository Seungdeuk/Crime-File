"""저장소 전체 대신 출시 허용 목록으로 재현 가능한 ARM64 배포 파일을 만든다."""
from pathlib import Path
import gzip
import hashlib
import io
import os
import re
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

OPS = Path(__file__).resolve().parent
ROOT = OPS.parents[1]
TOOLS = ("backup.py", "launch.py", "install.sh", "activate.sh", "edge.sh", "Caddyfile", "https.caddy",
         "caddy.conf", "crimefile.service", "crimefile-backup.service", "crimefile-renew.timer", "crimefile-renew.service")
DEPENDENCIES = set("fastapi pydantic pydantic_core uvicorn websockets annotated_doc annotated_types anyio click "
                   "h11 opentelemetry_api starlette typing_extensions typing_inspection idna".split())
WEB = re.compile(r"(?:index\.html|favicon\.svg|assets/[A-Za-z0-9_][A-Za-z0-9_.-]*-[A-Za-z0-9_-]{8}\.(?:js|css|woff2?)"
                 r"|licenses/(?:BlackHanSans|D2Coding|GowunBatang|NotoSerifKR|Pretendard)-OFL\.txt)")


def assemble(wheels, dest):
    if dest.resolve().is_relative_to(ROOT):
        raise ValueError("저장소 외부에 출력하세요.")
    entries = {}

    def put(name, path, normalize=False):
        if path.resolve() != path.absolute() or not path.is_file():
            raise ValueError("허용하지 않은 경로")
        data = path.read_bytes()
        entries[name] = data.replace(b"\r\n", b"\n") if normalize else data

    for name in TOOLS:
        put("ops/" + name, OPS / name, True)
    put("ops/crimefile-backup.timer", ROOT / "deploy/systemd/crimefile-backup.timer", True)
    put("ops/journal.conf", ROOT / "deploy/journald/crimefile.conf", True)
    for path in (ROOT / "backend/app").rglob("*"):
        name = path.relative_to(ROOT).as_posix()
        if re.fullmatch(r"backend/app/(?:[a-zA-Z_0-9]+/)*[a-zA-Z_0-9]+\.py", name) or name == "backend/app/db/schema.sql":
            put(name, path, True)
    dist = ROOT / "frontend/dist"
    for path in dist.rglob("*"):
        if not path.is_file():
            continue
        name = path.relative_to(dist).as_posix()
        if not WEB.fullmatch(name):
            raise ValueError("빌드에 허용하지 않은 파일 존재")
        put("site/" + name, path)
    for key in ("backend/app/db/schema.sql", "backend/app/tunnel.py", "site/index.html"):
        if not entries.get(key):
            raise ValueError("빌드 또는 서버 코드 누락")
    refs = re.findall(rb'"/(assets/[^"]+)"', entries["site/index.html"])
    if not refs or not all("site/" + n.decode() in entries for n in refs):
        raise ValueError("프런트엔드 참조 누락")
    pins = {k.replace("-", "_").lower(): v for k, v in re.findall(
        r"^([A-Za-z0-9_-]+)==([0-9.]+)", (ROOT / "deploy/requirements.lock").read_text("utf8"), re.M)}
    req = {}
    for whl in wheels.glob("*.whl"):
        name, ver, tags = whl.stem.split("-", 2)
        if name not in DEPENDENCIES or name in req or pins.get(name) != ver:
            raise ValueError("의존성 버전 또는 중복 오류")
        if tags != "py3-none-any" and not re.fullmatch(r"cp312-cp312-manylinux[0-9a-z_.]+_aarch64", tags):
            raise ValueError("ARM64 호환 휠 필요")
        with ZipFile(whl) as package:
            if package.testzip() is not None:
                raise ValueError("휠 손상")
        key = "wheels/" + whl.name
        put(key, whl)
        req[name] = f"{name}=={ver} --hash=sha256:{hashlib.sha256(entries[key]).hexdigest()}\n"
    if set(req) != DEPENDENCIES:
        raise ValueError("런타임 의존성 누락")
    entries["requirements.txt"] = "".join(req[k] for k in sorted(req)).encode()
    manifest = "".join(f"{hashlib.sha256(entries[k]).hexdigest()}  {k}\n" for k in sorted(entries)).encode()
    entries["SHA256SUMS"] = manifest
    version = hashlib.sha256(manifest).hexdigest()[:16]
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"crimefile-arm64-{version}.tar.gz"
    with TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / "build"
        with path.open("xb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as z:
            with tarfile.open(fileobj=z, mode="w") as tar:
                for name, body in sorted(entries.items()):
                    item = tarfile.TarInfo(name)
                    item.size = len(body)
                    item.mode = 0o644
                    tar.addfile(item, io.BytesIO(body))
        if not target.exists():
            os.link(path, target)
        elif path.read_bytes() != target.read_bytes():
            raise ValueError("같은 버전의 기존 파일이 다릅니다.")
    return target


if __name__ == "__main__":
    print(assemble(Path(sys.argv[1]), Path(sys.argv[2])))
