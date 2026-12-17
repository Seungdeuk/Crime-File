"""Bearer 토큰 인증. 토큰은 `{code}` 방에 속한 플레이어의 것이어야 한다."""
import sqlite3
from dataclasses import dataclass

from .security import tokens

_DUMMY_HASH = "0" * 64


@dataclass(frozen=True)
class AuthedPlayer:
    player_id: str
    room_id: str
    seat_no: int
    token_version: int


def normalize_code(code: str) -> str:
    return (code or "").strip().upper()


def authenticate(conn: sqlite3.Connection, room_code: str, token: str) -> AuthedPlayer | None:
    parsed = tokens.parse_token(token)
    if parsed is None:
        return None
    pid, secret = parsed
    row = conn.execute(
        "SELECT p.id, p.room_id, p.seat_no, p.token_version, p.token_hash, p.kicked "
        "FROM players p JOIN rooms r ON r.id = p.room_id WHERE p.id = ? AND r.code = ?",
        (pid, normalize_code(room_code)),
    ).fetchone()
    ok = tokens.verify(secret, row["token_hash"] if row else _DUMMY_HASH)
    if row is None or not ok or row["kicked"]:
        return None
    return AuthedPlayer(row["id"], row["room_id"], row["seat_no"], row["token_version"])


def bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()
