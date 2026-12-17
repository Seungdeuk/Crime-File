"""개인 복구 코드. 평문은 저장하지 않고 HMAC 해시만 저장한다. 트랜잭션은 호출자 소유."""
import hmac
import hashlib
import re
import secrets
from dataclasses import dataclass

import base64

from app.security.tokens import hash_secret

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 31자 (36 영숫자 - 0 O 1 I L). 8자리 ≈ 39.7비트
RECOVERY_TTL_MS = 6 * 3600 * 1000
REPLAY_WINDOW_MS = 120 * 1000  # 응답이 유실된 복구를 같은 코드로 다시 보낼 수 있는 시간 (계약 §5.3)
_NORM_RE = re.compile(r"[" + ALPHABET + r"]{8}")
_DUMMY_PLAYER = "0" * 32


def generate_code() -> str:
    s = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"{s[:4]}-{s[4:]}"


def normalize(code: str) -> str | None:
    if not isinstance(code, str) or len(code) > 64:
        return None
    s = code.upper().replace("-", "").replace(" ", "")
    return s if _NORM_RE.fullmatch(s) else None


def hash_code(secret: bytes, room_id: str, player_id: str, code: str) -> str:
    msg = f"{room_id}|{player_id}|{code}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def issue(conn, secret: bytes, room_id: str, player_id: str, now_ms: int) -> tuple[str, int]:
    code = generate_code()
    norm = normalize(code)
    assert norm is not None
    expires = now_ms + RECOVERY_TTL_MS
    conn.execute(
        "UPDATE players SET recovery_code_hash = ?, recovery_expires_at = ?, recovery_used_hash = NULL, "
        "recovery_used_at = NULL WHERE id = ? AND room_id = ?",
        (hash_code(secret, room_id, player_id, norm), expires, player_id, room_id),
    )
    return code, expires


def derive_token(secret: bytes, player_id: str, token_version: int) -> tuple[str, str]:
    """복구로 발급하는 토큰: HMAC(server_secret, "recov|player_id|token_version"). (토큰, 저장용 해시).

    token_version 은 발급 **후**의 버전이다. 같은 버전이면 항상 같은 토큰이라 응답이 유실돼도 같은 값을 다시 줄 수 있고,
    다음 복구(버전 +1)는 다른 토큰이 된다. 생성/입장용 `tokens.derive_token` 과는 별개다.
    """
    mac = hmac.new(secret, f"recov|{player_id}|{token_version}".encode("utf-8"), hashlib.sha256).digest()
    sec = base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")
    return f"{player_id}.{sec}", hash_secret(sec)


@dataclass(frozen=True)
class Redeemed:
    player_id: str
    token: str
    replay: bool = False  # True 면 120초 재전송: 아무것도 바꾸지 않았다


def redeem(conn, secret: bytes, room_id: str, seat_no: int, code: str, now_ms: int) -> Redeemed | None:
    norm = normalize(code)
    fmt_ok = norm is not None
    if norm is None:
        norm = "A" * 8  # 형식 불량도 같은 작업량을 쓰도록 더미 값
    row = None
    if isinstance(seat_no, int) and not isinstance(seat_no, bool):
        row = conn.execute(
            "SELECT id, recovery_code_hash, recovery_expires_at, kicked, token_version, token_hash, "
            "recovery_used_hash, recovery_used_at FROM players WHERE room_id = ? AND seat_no = ?",
            (room_id, seat_no),
        ).fetchone()
    seat_ok = row is not None
    pid = row[0] if seat_ok else _DUMMY_PLAYER
    stored = row[1] if seat_ok and row[1] else "0" * 64
    expires = row[2] if seat_ok and row[2] is not None else 0
    kicked = bool(row[3]) if seat_ok else True
    version = row[4] if seat_ok else 0
    used = row[6] if seat_ok and row[6] else "0" * 64
    used_at = row[7] if seat_ok and row[7] is not None else None

    computed = hash_code(secret, room_id, pid, norm)
    cbytes = computed.encode("ascii")
    match = hmac.compare_digest(cbytes, str(stored).encode("utf-8", "replace"))
    used_match = hmac.compare_digest(cbytes, str(used).encode("utf-8", "replace"))
    ok = seat_ok and fmt_ok and match and bool(row[1]) and expires > now_ms and not kicked
    if not ok:
        # 응답 유실 재전송: 방금 쓴 코드가 120초 안에, 그 사이 토큰이 그대로일 때만 같은 토큰을 다시 준다 (아무것도 쓰지 않는다)
        replay_ok = (seat_ok and fmt_ok and used_match and bool(row[6]) and used_at is not None
                     and 0 <= now_ms - used_at <= REPLAY_WINDOW_MS and not kicked)
        if replay_ok:
            token, token_hash = derive_token(secret, pid, version)
            if hmac.compare_digest(token_hash.encode("ascii"), str(row[5]).encode("utf-8", "replace")):
                return Redeemed(player_id=pid, token=token, replay=True)
        return None

    token, token_hash = derive_token(secret, pid, version + 1)
    cur = conn.execute(
        "UPDATE players SET token_hash = ?, token_version = token_version + 1, "
        "recovery_code_hash = NULL, recovery_expires_at = NULL, recovery_used_hash = ?, recovery_used_at = ? "
        "WHERE id = ? AND room_id = ? AND recovery_code_hash = ? AND token_version = ?",
        (token_hash, stored, now_ms, pid, room_id, stored, version),
    )
    if cur.rowcount != 1:
        return None
    return Redeemed(player_id=pid, token=token)
