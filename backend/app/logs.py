"""애플리케이션 로그 설정. 비밀(토큰·복구 코드·역할·정답)은 어떤 레벨에서도 남기지 않는다.

- `LOG_LEVEL` 은 `crimefile` 로거(앱 자신의 로그)에만 적용한다. 제3자 라이브러리의 DEBUG 를 켜지 않는다.
- uvicorn 을 `--log-level debug|trace` 로 띄우면 websockets 라이브러리가 `uvicorn.error` 로거에 WS 프레임을 기록한다.
  첫 프레임은 인증 토큰이고 이후 프레임은 상태(결과 단계의 정답 포함)이며, 잘라 써도 토큰 뒷부분이 남는다 → 프레임 줄은 버린다.
- 처리되지 않은 예외는 **메시지를 빼고** 종류와 위치만 남긴다 (검증 오류 메시지에는 입력값 = 시나리오 내용이 들어갈 수 있다).
"""
import logging
import traceback

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
APP_LOGGER = "crimefile"
_FRAME_LOGGERS = ("uvicorn.error", "websockets.server", "websockets.protocol")


class _DropWireData(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.levelno <= logging.DEBUG and str(record.msg).startswith(("< ", "> ")))


_wire_filter = _DropWireData()


def configure(level: str) -> None:
    log = logging.getLogger(APP_LOGGER)
    name = (level or "INFO").strip().upper()
    log.setLevel(name if name in LEVELS else "INFO")
    if not log.handlers and not logging.getLogger().handlers:  # uvicorn 은 루트에 핸들러를 달지 않는다
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        log.addHandler(handler)
    if name not in LEVELS:
        log.warning("LOG_LEVEL 값을 알 수 없어 INFO 를 사용합니다.")
    for n in _FRAME_LOGGERS:
        logging.getLogger(n).addFilter(_wire_filter)  # 같은 객체라 여러 번 불러도 한 번만 붙는다


def where(exc: BaseException, frames: int = 3) -> str:
    """예외가 난 위치(파일:줄 함수). 메시지·지역 변수·소스 줄은 넣지 않는다."""
    tb = traceback.extract_tb(exc.__traceback__)[-frames:]
    return " < ".join(f"{f.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{f.lineno} {f.name}" for f in reversed(tb))
