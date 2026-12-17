"""단일 HTTPS 원점 뒤에서 실행하는 Cloud Run용 게임 서버."""
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
import urllib.request


def configure():
    if any(key in os.environ for key in ("DIRECT_DATABASE_URL", "DIRECT_DATABASE_URL_FILE", "DB_PATH")):
        raise RuntimeError("웹 서비스에 이전용 DB 설정을 제공하지 마세요.")
    for key in ("SERVER_SECRET", "DATABASE_URL"):
        path = os.environ.get(key + "_FILE")
        if path:
            if key in os.environ:
                raise RuntimeError("비밀값 주입 경로가 중복됩니다.")
            os.environ[key] = Path(path).read_text(encoding="utf8").rstrip("\r\n")
        if not os.environ.get(key):
            raise RuntimeError("운영 비밀값이 없습니다.")
    os.environ.update(DB_AUTO_INIT="0", CRIMEFILE_DEV="0", TRUSTED_PROXY="0", SHOW_DEV_EPISODES="0")


def main():
    port = int(os.environ.get("PORT", "8080"))
    if not 1 <= port <= 65535:
        raise RuntimeError("포트 설정 오류")
    if sys.argv[1:] == ["--health"]:
        host = urlsplit(os.environ["PUBLIC_BASE_URL"]).netloc
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", headers={"Host": host})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=4) as res:
            return int(res.status != 200)
    import uvicorn
    from app.tunnel import create_app
    configure()
    app = create_app(cloud_run=True)
    uvicorn.run(app, host="0.0.0.0", port=port, workers=1, proxy_headers=False, access_log=False,
                server_header=False, timeout_graceful_shutdown=8, ws_max_size=4096,
                ws="websockets-sansio", log_level="warning")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit(f"서버 시작 또는 상태 확인 실패 ({type(exc).__name__})")
