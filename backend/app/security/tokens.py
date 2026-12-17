"""플레이어 토큰: "<player_id>.<secret>". DB 에는 sha256(secret) 만 저장한다."""
import base64
import hashlib
import hmac
import re
import secrets

_PID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SECRET_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")
_MAX_TOKEN_LEN = 256


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_token(player_id: str) -> tuple[str, str]:
    secret = secrets.token_urlsafe(32)  # 256 bit
    return f"{player_id}.{secret}", hash_secret(secret)


def derive_token(server_secret: bytes, request_id: str, player_id: str) -> tuple[str, str]:
    """결정적 토큰: HMAC(server_secret, 'tok|'+request_id+'|'+player_id)."""
    mac = hmac.new(server_secret, f"tok|{request_id}|{player_id}".encode("utf-8"), hashlib.sha256).digest()
    secret = base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")
    return f"{player_id}.{secret}", hash_secret(secret)


def parse_token(token: str) -> tuple[str, str] | None:
    if not isinstance(token, str) or not token or len(token) > _MAX_TOKEN_LEN:
        return None
    pid, sep, secret = token.partition(".")
    if not sep:
        return None
    if not _PID_RE.fullmatch(pid) or not _SECRET_RE.fullmatch(secret):
        return None
    return pid, secret


def verify(secret: str, stored_hash: str) -> bool:
    if not isinstance(secret, str) or not isinstance(stored_hash, str):
        return False
    return hmac.compare_digest(hash_secret(secret).encode("ascii"), stored_hash.encode("utf-8", "replace"))
