import os

import pytest

from .harness import EP_ROOT, SYN_ROOT, Env, G


@pytest.fixture
def envs(tmp_path, request):
    """`envs(root, **settings)` -> Env (테스트 끝에 닫힘). 같은 이름을 다시 쓰려면 db=... 로 구분."""
    made: list[Env] = []

    def _mk(root=SYN_ROOT, **kw) -> Env:
        if os.getenv("CF_E2E_POSTGRES") == "1":
            kw["database_url"] = request.getfixturevalue("pg_url")
        return Env(tmp_path, root, registry=made, **kw)

    yield _mk
    for e in made:
        e.close()


@pytest.fixture
def syn_env(envs):
    return envs(SYN_ROOT)


@pytest.fixture
def ep_env(envs):
    return envs(EP_ROOT)


@pytest.fixture
def mk_syn(syn_env):
    return lambda size=5, start=True: G.create(syn_env, "syn-location", size, start=start)


@pytest.fixture
def mk_ep(ep_env):
    return lambda size=5, start=True: G.create(ep_env, "ep00-lost-trophy", size, start=start)
