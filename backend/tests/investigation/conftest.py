import pytest
from fastapi.testclient import TestClient

from .helpers import EP00, EP00_ROOT, SYN, SYN_ROOT, make_env, new_game


@pytest.fixture
def syn_env(tmp_path):
    app, clock = make_env(tmp_path, SYN_ROOT, "syn")
    with TestClient(app) as client:
        yield app, clock, client


@pytest.fixture
def ep_env(tmp_path):
    app, clock = make_env(tmp_path, EP00_ROOT, "ep")
    with TestClient(app) as client:
        yield app, clock, client


@pytest.fixture
def syn(syn_env):
    """시작된 5인 합성 location 게임 (라운드: role_read). 필요한 곳에서 g.goto('r-inv1')."""
    app, clock, client = syn_env
    return new_game(client, app, clock, "syn-location", SYN, 5)


@pytest.fixture
def mk_syn(syn_env):
    app, clock, client = syn_env
    return lambda size=5, start=True: new_game(client, app, clock, "syn-location", SYN, size, start)


@pytest.fixture
def ep(ep_env):
    app, clock, client = ep_env
    return new_game(client, app, clock, "ep00-lost-trophy", EP00, 5)


@pytest.fixture
def mk_ep(ep_env):
    app, clock, client = ep_env
    return lambda size=5, start=True: new_game(client, app, clock, "ep00-lost-trophy", EP00, size, start)
