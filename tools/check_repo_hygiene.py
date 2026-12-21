"""Git에 비공개 시나리오·비밀 데이터가 추적(또는 곧 추적될 상태)되지 않는지 검사한다.

사용법:
    python tools/check_repo_hygiene.py            # 저장소 어디서든 실행 가능 (실패 시 종료 코드 1)
    python tools/check_repo_hygiene.py --root 경로
    python tools/check_repo_hygiene.py --history          # 전체 Git 이력에서 금지 경로도 검사 (CI 에서 사용)
    python tools/check_repo_hygiene.py --update-manifest  # 공개 시나리오 내용 매니페스트를 의도적으로 갱신

pre-commit 훅은 tools/hooks/pre-commit (tools/install_hooks.* 로 설치, 자동 설치하지 않음). 훅은 --no-verify 로 건너뛸 수 있으므로 최종 권한은 CI 에 있다.
검사 대상: 추적 중인 파일, 그리고 '무시되지 않은 미추적 파일'(git add . 하면 들어갈 파일). 파일 이름만 보며 내용은 읽거나 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path, PurePosixPath

SCENARIO_ROOT = "backend/scenarios"
ALLOWLIST_FILE = f"{SCENARIO_ROOT}/PUBLIC_ALLOWLIST"
# 비교는 모두 소문자로 한다 (Windows/macOS 대소문자 무시 파일시스템 대비)
FORBIDDEN_SUFFIXES = (".zip", ".7z", ".rar", ".tar", ".tgz", ".gz", ".bz2", ".xz", ".bak",
                      ".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".pem", ".key",
                      ".sqlite-wal", ".sqlite-shm", ".sqlite3-wal", ".sqlite3-shm", ".db-journal",
                      ".sqlite-journal", ".sqlite3-journal", ".dump", ".backup", ".pfx", ".p12", ".jks",
                      ".log", ".har", ".dpapi", ".ppk", ".kdbx", ".pgpass", ".pgdump",
                      ".trace", ".mp4", ".webm")
MANIFEST_FILE = f"{SCENARIO_ROOT}/PUBLIC_MANIFEST.sha256"
# 테스트 전용 합성 시나리오(실제 본편 아님). 이 폴더 아래의 scenario.json / variants/<N>.json 만 허용한다 (소문자 기준, 명시적 목록).
SYNTHETIC_FIXTURE_ROOTS = ("backend/tests/fixtures/scenarios/syn-location",)
MAX_SCENARIO_FILE_BYTES = 5 * 1024 * 1024
KIT_PREFIX = "scenario-authoring-kit"
MANIFEST_HEADER = (
    "# 공개 시나리오 폴더(PUBLIC_ALLOWLIST)의 파일 내용 해시. 형식: <sha256>  <backend/scenarios 기준 상대 경로>\n"
    "# 텍스트 파일은 CRLF->LF 정규화 후 해시, 바이너리는 원본 그대로. 의도적 변경 시에만:\n"
    "#   python tools/check_repo_hygiene.py --update-manifest\n"
)
REQUIRED_GITIGNORE = ["private_scenarios/", "*.zip", ".env", "*.db"]
REQUIRED_DOCKERIGNORE = ["private_scenarios", "*.zip", ".env", "backend/scenarios/*"]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _toplevel(root: Path) -> Path:
    return Path(_git(root, "rev-parse", "--show-toplevel").strip())


def _files(top: Path) -> list[str]:
    tracked = _git(top, "-c", "core.quotepath=off", "ls-files", "-z").split("\0")
    untracked = _git(top, "-c", "core.quotepath=off", "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    return sorted({p for p in tracked + untracked if p})


def _read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]


def _allowlist(top: Path) -> set[str]:
    return {ln.lower() for ln in _read_lines(top / ALLOWLIST_FILE) if ln and not ln.startswith("#")}


def check_paths(files: list[str], allow: set[str]) -> list[str]:
    problems: list[str] = []
    root_prefix = SCENARIO_ROOT + "/"
    for f in files:
        low = f.lower()
        parts = PurePosixPath(low).parts
        name = parts[-1]
        if any("private_scenarios" in p or "scenarios_private" in p or "private-scenarios" in p for p in parts):
            problems.append(f"비공개 시나리오 경로: {f}")
        if low.endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"금지된 파일 형식(압축·DB·키·백업): {f}")
        if any(p.startswith(KIT_PREFIX) for p in parts):
            problems.append(f"시나리오 작성 키트 파일: {f}")
        if (name.endswith(".env") or ".env." in name) and not name.endswith(".env.example"):
            problems.append(f"환경 파일: {f}")
        if (any(part in parts for part in (".gcloud", "secrets", "migration-backups", "pgdata", "test-results"))
                or name in ("id_rsa", "id_ed25519", ".netrc", ".envrc", "pgpass.conf",
                            ".pg_service.conf", "storagestate.json")
                or ".tfstate" in name or (name.startswith("auth-state") and name.endswith(".json"))
                or (name.endswith(".json") and any(marker in name for marker in
                    ("credentials", "service_account", "service-account", "serviceaccount", "gcp-key", "firebase-adminsdk")))):
            problems.append("인증 정보 또는 로컬 전용 경로 감지")
        if low.startswith(root_prefix) and low not in (ALLOWLIST_FILE.lower(), MANIFEST_FILE.lower()):
            rest = parts[2:]
            # backend/scenarios 바로 아래 파일이거나, 허용 목록에 없는 폴더 아래의 모든 파일
            if len(rest) < 2 or rest[0] not in allow:
                problems.append(f"PUBLIC_ALLOWLIST 에 없는 시나리오 영역 파일: {f}")
        elif any(low.startswith(r + "/") for r in SYNTHETIC_FIXTURE_ROOTS):
            pass  # 명시적으로 허용된 합성 픽스처 (다른 경로의 시나리오 파일은 아래 규칙으로 계속 차단)
        elif name == "scenario.json" or (len(parts) >= 2 and parts[-2] == "variants" and name.endswith(".json") and name[:-5].isdigit()):
            problems.append(f"허용된 위치 밖의 시나리오 파일: {f}")
    return problems


def _is_text(data: bytes) -> bool:
    return b"\0" not in data[:8192]


def hash_file(path: Path) -> str:
    """텍스트는 CRLF->LF 정규화 후, 바이너리는 원본 그대로 SHA-256 을 계산한다. 내용은 출력하지 않는다."""
    data = path.read_bytes()
    if _is_text(data):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _scope(files: list[str], allow: set[str]) -> list[str]:
    """허용 목록 폴더 아래의 파일(backend/scenarios 기준 상대 경로, 원래 대소문자)."""
    prefix = SCENARIO_ROOT + "/"
    out = []
    for f in files:
        if f.lower().startswith(prefix):
            rel = f[len(prefix):]
            parts = PurePosixPath(rel.lower()).parts
            if len(parts) >= 2 and parts[0] in allow:
                out.append(rel)
    return sorted(out)


def _compute_hashes(top: Path, rels: list[str]) -> tuple[dict[str, str], list[str]]:
    hashes: dict[str, str] = {}
    missing: list[str] = []
    for rel in rels:
        p = top / SCENARIO_ROOT / rel
        if p.is_file():
            hashes[rel] = hash_file(p)
        else:
            missing.append(rel)
    return hashes, missing


def _read_manifest(top: Path) -> tuple[dict[str, str] | None, list[str]]:
    path = top / MANIFEST_FILE
    if not path.is_file():
        return None, []
    entries: dict[str, str] = {}
    problems: list[str] = []
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sha, sep, rel = line.partition("  ")
        rel = rel.strip()
        if not sep or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha) or not rel:
            problems.append(f"PUBLIC_MANIFEST.sha256 {n}번째 줄 형식 오류")
        elif rel in entries:
            problems.append(f"PUBLIC_MANIFEST.sha256 중복 항목: {rel}")
        else:
            entries[rel] = sha
    return entries, problems


def check_manifest(top: Path, files: list[str], allow: set[str]) -> list[str]:
    problems: list[str] = []
    scope = _scope(files, allow)
    entries, problems_fmt = _read_manifest(top)
    problems += problems_fmt
    if entries is None:
        if scope:
            problems.append(f"{MANIFEST_FILE} 파일이 없습니다 (--update-manifest 로 생성)")
        return problems
    hashes, missing = _compute_hashes(top, scope)
    for rel in missing:
        problems.append(f"공개 시나리오 파일이 작업 트리에 없음: {rel}")
    for rel in sorted(set(scope) - set(entries)):
        problems.append(f"매니페스트에 없는 파일(추가됨): {SCENARIO_ROOT}/{rel}")
    for rel in sorted(set(entries) - set(scope)):
        problems.append(f"매니페스트에 있으나 파일이 없음(삭제됨 또는 허용 목록 밖): {SCENARIO_ROOT}/{rel}")
    for rel in sorted(set(entries) & set(hashes)):
        if entries[rel] != hashes[rel]:
            problems.append(f"내용 해시 불일치(변경됨): {SCENARIO_ROOT}/{rel}")
    # 매니페스트 파일 자체가 .gitignore 로 무시되어 커밋되지 않으면 CI 가 항상 실패한다
    if (top / MANIFEST_FILE).is_file() and MANIFEST_FILE not in set(_git(top, "ls-files", "-z").split("\0")):
        r = subprocess.run(["git", "-C", str(top), "check-ignore", "-q", MANIFEST_FILE], capture_output=True)
        if r.returncode == 0:
            problems.append(f"{MANIFEST_FILE} 이(가) .gitignore 로 무시됨 — '!{MANIFEST_FILE}' 예외가 필요")
    return problems


def update_manifest(top: Path, files: list[str], allow: set[str]) -> list[str]:
    """매니페스트를 다시 쓰고 변경된 파일 이름만 줄 단위 메시지로 반환한다."""
    scope = _scope(files, allow)
    hashes, _ = _compute_hashes(top, scope)
    old, _ = _read_manifest(top)
    old = old or {}
    msgs = [f"추가: {r}" for r in sorted(set(hashes) - set(old))]
    msgs += [f"변경: {r}" for r in sorted(set(hashes) & set(old)) if hashes[r] != old[r]]
    msgs += [f"제거: {r}" for r in sorted(set(old) - set(hashes))]
    body = "".join(f"{hashes[r]}  {r}\n" for r in sorted(hashes))
    (top / MANIFEST_FILE).write_text(MANIFEST_HEADER + body, encoding="utf-8", newline="\n")
    return msgs


def check_sizes(top: Path, files: list[str]) -> list[str]:
    problems = []
    for f in files:
        if f.lower().startswith((SCENARIO_ROOT + "/", *(r + "/" for r in SYNTHETIC_FIXTURE_ROOTS))):
            p = top / f
            if p.is_file() and p.stat().st_size > MAX_SCENARIO_FILE_BYTES:
                problems.append(f"5 MB 초과 시나리오 파일: {f}")
    return problems


def history_files(top: Path) -> list[str]:
    out = _git(top, "-c", "core.quotepath=off", "log", "--all", "-m", "--name-only", "--pretty=format:", "-z")
    return sorted({p.strip("\n") for p in out.split("\0") if p.strip("\n")})


def history_problems(top: Path) -> list[str]:
    """모든 브랜치·태그의 전체 이력에서 한 번이라도 커밋된 금지 경로를 찾는다 (지금은 삭제되었어도 검출)."""
    return [f"[이력] {p}" for p in check_paths(history_files(top), _allowlist(top))]


def run_checks(root: Path) -> list[str]:
    """문제 목록을 반환한다. 빈 리스트면 통과."""
    top = _toplevel(root)
    files, allow = _files(top), _allowlist(top)
    problems = check_paths(files, allow)
    problems += check_manifest(top, files, allow)
    problems += check_sizes(top, files)

    gi = set(_read_lines(top / ".gitignore"))
    for pat in REQUIRED_GITIGNORE:
        if pat not in gi:
            problems.append(f".gitignore 에 필수 패턴 누락: {pat}")
    di = set(_read_lines(top / ".dockerignore"))
    for pat in REQUIRED_DOCKERIGNORE:
        if pat not in di:
            problems.append(f".dockerignore 에 필수 패턴 누락: {pat}")
    return problems


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="저장소 위생 검사 (비공개 시나리오 추적 방지)")
    ap.add_argument("--root", default=".", help="저장소 안의 경로 (기본: 현재 폴더)")
    ap.add_argument("--history", action="store_true", help="전체 Git 이력(모든 ref)에서 금지 경로도 검사")
    ap.add_argument("--update-manifest", action="store_true", help="PUBLIC_MANIFEST.sha256 을 현재 파일 내용으로 다시 생성 (의도적 변경 전용)")
    args = ap.parse_args(argv)
    try:
        if args.update_manifest:
            top = _toplevel(Path(args.root))
            msgs = update_manifest(top, _files(top), _allowlist(top))
            print("매니페스트 갱신: " + (f"{len(msgs)}개 파일 변경" if msgs else "변경 없음"))
            for m in msgs:
                print(f"  {m}")
        problems = run_checks(Path(args.root))
        if args.history:
            problems += history_problems(_toplevel(Path(args.root)))
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"git 실행에 실패했습니다: {type(e).__name__}", file=sys.stderr)
        return 2
    if problems:
        print("저장소 위생 검사 실패:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("저장소 위생 검사 통과: 비공개 시나리오·비밀 파일이 추적되지 않습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
