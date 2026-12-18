"""Git에 노출될 수 있는 자료를 로컬에서 검사한다. 원문과 파일명은 출력하지 않는다."""
import argparse
import getpass
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

RULES = {
    "home_directory": rb"(?i)(?:[a-z]:[\\/]+users[\\/]+|/(?:users|home)/)(?!(?:someone|CHANGE_ME)[\\/])[\w.@-]+[\\/]",
    "neon_endpoint": rb"(?i)\bep-[\w-]+(?:\.[\w-]+)*\.neon\.tech\b",
    "bearer_token": rb"(?i)\bBearer\s+[a-z0-9_.~-]{32,}",
    "session_literal": rb'''(?i)["'](?:token|recoveryCode|refreshToken|accessToken)["']\s*:\s*["'][a-z0-9_.~-]{24,}["']''',
    "gcp_identity": rb"(?i)[\w.-]+@[\w.-]+\.iam\.gserviceaccount\.com\b",
    "database_url": rb"postgres(?:ql)?://[^/\s:@]+:[^/\s@]{5,}@(?:[\w.-]+\.neon\.tech|[\w.-]+\.[a-z]{2,})\b",
    "neon_token": rb"\b(?:npg_|neon_api_key_)[a-zA-Z0-9_-]{12,}",
    "private_key": rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----",
    "cloud_key": rb"\b(?:AIza[\w-]{35}|ya29\.[\w.-]{24,}|GOCSPX-[\w-]{15,}|AKIA[A-Z0-9]{16})\b",
    "service_account": rb'"(?:private_key_id|refresh_token|client_secret)"\s*:\s*"[\w/+=.-]{15,}"',
    "git_token": rb"\b(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{30,}",
    "assigned_secret": rb'''(?im)^\s*(?:export\s+)?(?:SERVER_SECRET|PGPASSWORD|POSTGRES_PASSWORD|NEON_API_KEY|CF_DEV_\w+)\s*=\s*['"]?[a-zA-Z0-9/+_=-]{20,}''',
    "personal_path": rb"(?i)(?:[a-z]:[\\/]+users[\\/]+|/users/|/home/)" + re.escape(getpass.getuser().encode()) + rb"[\\/]",
}
CHECKS = {k: re.compile(v) for k, v in RULES.items()}


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def objects(ids):
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        for oid in sorted(ids):
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            _, kind, size = proc.stdout.readline().split()
            data = proc.stdout.read(int(size))
            if len(data) != int(size) or proc.stdout.read(1) != b"\n":
                raise RuntimeError("Git 객체 읽기 실패")
            if kind in (b"blob", b"commit", b"tag"):
                yield data
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Git 객체 조회 실패")


def scan(label, entries):
    seen = 0
    counts = Counter()
    for data in entries:
        seen += 1
        if b"\0" in data[:8192]:
            continue
        counts.update(key for key, pattern in CHECKS.items() if pattern.search(data))
    sys.stdout.write(f"{label} {seen} {dict(counts)}\n")
    return bool(counts)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--dist", action="store_true")
    opts = ap.parse_args()
    if git("rev-parse", "--show-prefix").strip():
        raise RuntimeError("저장소 루트에서 실행하세요.")
    names = git("ls-files", "-co", "--exclude-standard", "-z").decode().split("\0")
    paths = [Path(p) for p in names if p]
    hit = scan("worktree", (p.read_bytes() for p in paths if not p.is_symlink() and p.is_file()))
    staged = git("ls-files", "-s", "-z").split(b"\0")
    hit |= scan("index", objects({row.split()[1] for row in staged if row}))
    if opts.history:
        ids = git("rev-list", "--objects", "--no-object-names", "--all").splitlines()
        hit |= scan("history", objects(set(ids)))
    if opts.dist:
        dist = Path("frontend/dist")
        if not (dist / "index.html").exists():
            raise RuntimeError("프런트엔드 빌드가 필요합니다.")
        hit |= scan("dist", (p.read_bytes() for p in dist.rglob("*") if not p.is_symlink() and p.is_file()))
    return int(hit)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.stderr.write(f"검사 중단 ({type(exc).__name__})\n")
        sys.exit(2)
