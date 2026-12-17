"""검증 결과 항목. 메시지에는 ID와 경로만 쓰고 시나리오 본문(정답·비밀)은 절대 넣지 않는다."""
from dataclasses import dataclass
from typing import Literal

Level = Literal["error", "warning"]


@dataclass(frozen=True)
class Issue:
    level: Level
    code: str
    path: str
    message: str

    def format(self) -> str:
        tag = "오류" if self.level == "error" else "경고"
        where = f" {self.path}:" if self.path else ""
        return f"[{tag}] {self.code}{where} {self.message}"

    def to_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "path": self.path, "message": self.message}


def error(code: str, path: str, message: str) -> Issue:
    return Issue("error", code, path, message)


def warning(code: str, path: str, message: str) -> Issue:
    return Issue("warning", code, path, message)


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)
