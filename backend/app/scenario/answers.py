"""퍼즐 정답 비교 규칙. 검증기와 서버가 같은 함수를 쓴다."""
import hmac
import unicodedata


def normalize(text: str, ignore_spaces: bool = False) -> str:
    words = unicodedata.normalize("NFKC", text).casefold().split()
    return ("" if ignore_spaces else " ").join(words)


def matches(puzzle, answer: str) -> bool:
    given = normalize(answer, puzzle.ignoreSpaces).encode()
    # 모든 정답과 비교한다 (몇 번째에서 맞았는지가 시간으로 드러나지 않게)
    return any([hmac.compare_digest(given, normalize(a, puzzle.ignoreSpaces).encode()) for a in puzzle.answers])
