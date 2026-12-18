"""배포된 코드와 영속 데이터가 일치할 때만 단일 프로세스를 시작한다."""
import ipaddress
import logging
import os
from pathlib import Path
import sqlite3
import sys
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/var/lib/crimefile")
sys.path.insert(0, str(ROOT / "backend"))


def preflight(data, allow_fixtures=False):
    from app.scenario.loader import load_catalog
    catalog = load_catalog([data / "scenarios"], lint=False)
    if not catalog.ok or not catalog.packages:
        raise ValueError("시나리오 경로 또는 필수 자산 오류")
    if not allow_fixtures and any(p.scenario.episode == 0 or p.scenario.id.startswith("syn-")
                                  for p in catalog.packages):
        raise ValueError("비공개 경로에 시험 패키지 존재")
    db = data / "db" / "rooms.db"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("DB 무결성 오류")
        for sid, n, digest in conn.execute(
            "SELECT scenario_id, variant, scenario_hash FROM rooms WHERE status IN ('LOBBY','RUNNING','RESULT')"
        ):
            pkg = catalog.by_id(sid)
            if not pkg or n not in pkg.variants or pkg.variants[n].hash != digest:
                raise ValueError("기존 방과 패키지 불일치")
    key = (data / "server_secret.txt").read_text("ascii").strip()
    if len(key) < 32:
        raise ValueError("키 길이 오류")
    return key


def main():
    if "DATABASE_URL" in os.environ or "DIRECT_DATABASE_URL" in os.environ:
        raise ValueError("SQLite launcher: unexpected PostgreSQL settings")
    import uvicorn
    from app.tunnel import create_app
    ip = ipaddress.IPv4Address(os.environ["CF_IP"])
    if not ip.is_global or ip.is_multicast:
        raise ValueError("공인 IPv4 필요")
    origin = "https://" + str(ip)
    os.environ.update(SERVER_SECRET=preflight(DATA), PUBLIC_BASE_URL=origin, CORS_ORIGINS=origin,
                      SCENARIO_DIR=str(DATA / "scenarios"), DB_PATH=str(DATA / "db" / "rooms.db"),
                      CRIMEFILE_DIST=str(ROOT / "site"), SHOW_DEV_EPISODES="0", CRIMEFILE_DEV="0",
                      TRUSTED_PROXY="1", TRUSTED_PROXY_HOPS="1", LOG_LEVEL="ERROR")
    if not (ROOT / "site/index.html").is_file():
        raise ValueError("빌드 누락")
    if sys.argv[1:] == ["--check"]:
        return
    if sys.argv[1:]:
        raise ValueError("잘못된 인수")
    uvicorn.run(create_app(), host="127.0.0.1", port=8000, workers=1, ws_max_size=4096,
                loop="asyncio", http="h11", ws="websockets-sansio", server_header=False,
                access_log=False, proxy_headers=False, log_level="warning", timeout_graceful_shutdown=12)


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    try:
        main()
    except Exception as exc:
        sys.exit(f"서버 시작 실패 ({type(exc).__name__}). 배포본과 데이터 경로를 확인하세요.")
