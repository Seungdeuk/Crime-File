"""Docker 전용 일회용 PostgreSQL에서 합성 회귀 테스트를 실행한다."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "pgvector/pgvector:0.8.7-pg17"
E2E = ["tests/e2e/test_" + name + ".py" for name in
       ("concurrency", "votes", "restart", "ws_reconnect", "full_game_syn")]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, stderr=subprocess.PIPE).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e2e", action="store_true", help="합성 게임 E2E도 양쪽 DB에서 실행")
    args = parser.parse_args()
    name = "cf-pg-test-" + secrets.token_hex(8)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG") and
           k.upper() not in {"DATABASE_URL", "DIRECT_DATABASE_URL", "SERVER_SECRET", "DB_PATH",
                             "CF_E2E_POSTGRES", "PYTEST_ADDOPTS"}}
    env["SCENARIO_DIR"] = str(ROOT / "backend/tests/fixtures/scenarios")
    with TemporaryDirectory(prefix="cf-qa-") as directory:
        password = secrets.token_hex(32)
        key = Path(directory) / "pw"
        key.write_text(password, encoding="ascii")
        if os.name == "posix":
            key.chmod(0o444)  # 상위 임시 폴더는 소유자 전용
        cid = docker("run", "--rm", "-d", "--name", name, "--tmpfs", "/var/lib/postgresql/data",
                     "--mount", f"type=bind,src={key},dst=/run/secrets/key,readonly",
                     "-e", "POSTGRES_PASSWORD_FILE=/run/secrets/key", "-p", "127.0.0.1::5432",
                     IMAGE, "-c", "log_min_error_statement=panic", "-c", "log_error_verbosity=terse")
        try:
            port = int(docker("port", cid, "5432/tcp").rsplit(":", 1)[1])
            for _ in range(60):
                try:
                    docker("exec", cid, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
                    break
                except subprocess.CalledProcessError:
                    time.sleep(1)
            else:
                raise RuntimeError("PostgreSQL 기동 시간 초과")
            env["PG_TEST_URL"] = f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"

            def run(*targets):
                subprocess.run([sys.executable, "-B", "-m", "pytest", "-ra", "--tb=no",
                                "--show-capture=no", "-p", "no:cacheprovider", *targets],
                               cwd=ROOT / "backend", env=env, check=True)

            run("tests/postgres")
            if args.e2e:
                for mode in ("0", "1"):
                    env["CF_E2E_POSTGRES"] = mode
                    run(*E2E, "-k", "not evidence_mode_parallel and not scenario_removed")
        finally:
            docker("stop", cid)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit(f"로컬 PostgreSQL 테스트 중단 ({type(exc).__name__})")
