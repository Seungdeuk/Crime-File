"""API 오류. 응답 형식: {"error": {"code": "<snake_case>", "message": "<한국어>"}}"""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


def unauthorized() -> ApiError:
    # 토큰 오류 / 다른 방 / 없는 방을 구분할 수 없도록 항상 같은 응답
    return ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
