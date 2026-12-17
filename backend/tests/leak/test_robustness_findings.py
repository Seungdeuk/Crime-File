"""Real defects found by adversarial input. These tests FAIL today and must stay failing until the application is fixed.

They use raise_server_exceptions=False so an unhandled exception shows up as the HTTP 500 a real client would see.
"""
import json

import pytest
from fastapi.testclient import TestClient

from .harness import Rec_Client, rid


@pytest.fixture
def qc(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _new_started(qc):
    from .conftest import new_game
    return new_game(Rec_Client(qc), 5, start=True)


@pytest.mark.parametrize("seat", [2**63, 10**30, -(2**63) - 1])
def test_recover_out_of_range_seat_is_uniform_invalid_recovery(qc, seat):
    """Room-existence oracle: for an EXISTING room a seatNo outside int64 makes sqlite raise OverflowError -> HTTP 500,
    for a NONEXISTENT room the same request returns the uniform 400 invalid_recovery. Because the exception happens before
    the throttle records anything, the oracle is unthrottled (contract §4/§6: existence must not be revealed)."""
    g = _new_started(qc)
    ex = qc.post(f"/api/rooms/{g.code}/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
    no = qc.post("/api/rooms/QQQQQQ/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
    assert no.status_code == 400
    assert (ex.status_code, ex.text) == (no.status_code, no.text)


def test_lone_surrogate_in_json_string_is_a_client_error_not_500(qc):
    """A JSON string holding a lone surrogate escape is accepted by the JSON parser; hashing/encoding it raises
    UnicodeEncodeError -> 500 (unauthenticated on POST /api/rooms, authenticated on every other POST)."""
    body = ('{"requestId":"%s","scenarioId":"ep00-lost-trophy","players":5,"nickname":"BSud800"}' % rid()).replace("BS", chr(92)).encode()
    r = qc.post("/api/rooms", content=body, headers={"content-type": "application/json"})
    assert r.status_code in (400, 422), r.status_code
    g = _new_started(qc)
    b2 = ('{"requestId":"%s","toPlayerId":"BSud800"}' % rid()).replace("BS", chr(92)).encode()
    r = qc.post(f"/api/rooms/{g.code}/transfer-host", content=b2,
                headers={"content-type": "application/json", **g.host.h})
    assert r.status_code in (400, 422), r.status_code
