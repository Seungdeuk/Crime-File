"""Compose 개발망에서만 사용하는 합성 게임 서버."""
import os
from pathlib import Path
from urllib.parse import quote

import uvicorn


def secret(name: str) -> str:
    value = (Path("/run/secrets") / name).read_text(encoding="utf8").strip()
    if len(value) < 32:
        raise RuntimeError("개발 환경 키가 비어 있거나 너무 짧습니다.")
    return value


if __name__ == "__main__":
    password = quote(secret("db_app"), safe="")
    os.environ["DATABASE_URL"] = f"postgresql://crimefile_app:{password}@db:5432/crimefile_dev"
    os.environ["SERVER_SECRET"] = secret("game_secret")
    uvicorn.run("app.main:create_app", factory=True, host="0.0.0.0", port=8000, workers=1,
                proxy_headers=False, access_log=False, server_header=False, ws_max_size=4096,
                log_level="warning")
