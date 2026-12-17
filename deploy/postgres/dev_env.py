"""로컬 Compose 키 세 개를 한 번 생성한다. 기존 값을 덮어쓰거나 출력하지 않는다."""
import os
from pathlib import Path
import secrets


def create(target: Path) -> None:
    if target.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise SystemExit("저장소 밖의 개인용 폴더를 지정하세요.")
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in ("db_admin", "db_app", "game_secret"):
        # 호스트의 상위 폴더는 소유자 전용, 컨테이너는 지정한 파일만 읽기 전용으로 받는다.
        path = target / name
        with path.open("x", encoding="ascii") as out:
            out.write(secrets.token_hex(32))
        if os.name == "posix":
            path.chmod(0o444)


if __name__ == "__main__":
    try:
        create(Path(os.environ["CF_DEV_SECRETS_DIR"]).expanduser())
    except KeyError:
        raise SystemExit("CF_DEV_SECRETS_DIR을 지정하세요.") from None
    except FileExistsError:
        raise SystemExit("기존 파일을 보존했습니다. 다시 생성할 필요가 없습니다.") from None
