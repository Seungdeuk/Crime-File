"""X-Forwarded-For 신뢰 경계: TRUSTED_PROXY(0/1)와 TRUSTED_PROXY_HOPS(settings.trusted_proxy_hops, 기본 1)."""
from types import SimpleNamespace

import pytest

from app.api.deps import client_ip

SOCK = "192.0.2.10"  # 앱에 직접 붙은 상대 (프록시 또는 직접 접속자)


def req(xff=None, host=SOCK):
    headers = {} if xff is None else {"x-forwarded-for": xff}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=host) if host else None)


def ctx_(trusted, hops=None):
    s = SimpleNamespace(trusted_proxy=trusted)
    if hops is not None:
        s.trusted_proxy_hops = hops
    return SimpleNamespace(settings=s)


def test_untrusted_proxy_ignores_header_entirely():
    assert client_ip(req("1.1.1.1, 2.2.2.2"), ctx_(False)) == SOCK
    assert client_ip(req("1.1.1.1", host=None), ctx_(False)) == "unknown"


def test_single_proxy_uses_rightmost_value_default_hops():
    c = ctx_(True)  # trusted_proxy_hops 필드가 없어도(Lead 가 추가하기 전) 1
    assert client_ip(req("203.0.113.5"), c) == "203.0.113.5"
    assert client_ip(req("6.6.6.6, 7.7.7.7, 203.0.113.5"), c) == "203.0.113.5"  # 왼쪽의 위조 값은 무시
    assert client_ip(req("203.0.113.5 "), c) == "203.0.113.5"
    assert client_ip(req(None), c) == SOCK  # 헤더 없음(프록시를 거치지 않은 직접 접속): 소켓 주소
    assert client_ip(req(""), c) == SOCK
    assert client_ip(req("1.2.3.4,"), c) == SOCK  # 프록시가 빈 값을 덧붙일 리 없다: 믿지 않는다


def test_two_proxies_use_second_from_right():
    c = ctx_(True, 2)  # CDN -> 프록시 -> 앱: "client, cdn"
    assert client_ip(req("203.0.113.5, 198.51.100.1"), c) == "203.0.113.5"
    assert client_ip(req("6.6.6.6, 203.0.113.5, 198.51.100.1"), c) == "203.0.113.5"  # 위조 값은 더 왼쪽
    assert client_ip(req("198.51.100.1"), c) == SOCK  # 기대보다 짧다 = 설정 오류: 위조 가능한 값을 믿지 않고 소켓 주소


@pytest.mark.parametrize("bad", [0, -1, "2", None, True, 1.5])
def test_invalid_hops_fall_back_to_one(bad):
    c = ctx_(True, bad)
    assert client_ip(req("6.6.6.6, 203.0.113.5"), c) == "203.0.113.5"


def test_hops_ignored_when_proxy_untrusted():
    assert client_ip(req("1.1.1.1, 2.2.2.2"), ctx_(False, 2)) == SOCK


def test_value_is_truncated():
    assert len(client_ip(req("x" * 500), ctx_(True))) == 64


def test_throttle_key_follows_hops_end_to_end(make_client):
    """실제 라우트: 2단 프록시(hops=2)에서 왼쪽 위조 값을 바꿔도 같은 클라이언트이고, 오른쪽 프록시 값은 키가 아니다."""
    c = make_client(trusted_proxy=True)
    c.app.state.ctx.settings.trusted_proxy_hops = 2
    for i in range(31):  # 같은 클라이언트가 위조 접두사를 바꿔 가며 없는 방 코드를 조회
        r = c.get("/api/rooms/ZZZZZZ/preview", headers={"X-Forwarded-For": f"10.9.9.{i}, 203.0.113.5, 198.51.100.1"})
        assert r.status_code == 404
    blocked = c.get("/api/rooms/ZZZZZZ/preview", headers={"X-Forwarded-For": "10.0.0.1, 203.0.113.5, 198.51.100.1"})
    assert blocked.status_code == 429  # 위조 접두사를 바꿔도 같은 키(203.0.113.5)
    other = c.get("/api/rooms/ZZZZZZ/preview", headers={"X-Forwarded-For": "10.0.0.1, 203.0.113.99, 198.51.100.1"})
    assert other.status_code == 404  # 다른 클라이언트는 영향 없음
