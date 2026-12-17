"""멱등성 키 기록. 호출자의 쓰기 트랜잭션 안에서 동작한다 (commit/begin 하지 않음)."""
import hashlib
import json
from typing import Literal


class IdempotencyConflict(Exception):
    """같은 (scope, request_id) 에 다른 fingerprint."""


def fingerprint(method: str, path: str, body: dict | None) -> str:
    clean = {k: v for k, v in (body or {}).items() if k != "requestId"}
    canon = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    raw = f"{method.upper()}\n{path}\n{canon}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def check(conn, scope: str, request_id: str, fp: str) -> Literal["new", "duplicate"]:
    row = conn.execute(
        "SELECT fingerprint FROM idempotency WHERE scope = ? AND request_id = ?",
        (scope, request_id),
    ).fetchone()
    if row is None:
        return "new"
    if row[0] != fp:
        raise IdempotencyConflict(request_id)
    return "duplicate"


def record(conn, scope: str, request_id: str, fp: str, status_code: int, now_ms: int) -> None:
    conn.execute(
        "INSERT INTO idempotency (scope, request_id, fingerprint, status_code, created_at) VALUES (?, ?, ?, ?, ?)",
        (scope, request_id, fp, status_code, now_ms),
    )


def purge(conn, now_ms: int, max_age_ms: int = 86_400_000) -> int:
    cur = conn.execute("DELETE FROM idempotency WHERE created_at < ?", (now_ms - max_age_ms,))
    return cur.rowcount
