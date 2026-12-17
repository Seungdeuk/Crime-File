import json
import shutil
from pathlib import Path

import pytest

from app.scenario.loader import load_package

pytest_plugins = ["tests.pg_fixture"]


@pytest.fixture(autouse=True)
def isolate_server_env(monkeypatch):
    for name in ("DATABASE_URL", "DIRECT_DATABASE_URL", "PGHOSTADDR", "PGSERVICE"):
        monkeypatch.delenv(name, raising=False)


REPO = Path(__file__).resolve().parents[2]
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"


@pytest.fixture
def ep00_dir(tmp_path) -> Path:
    dst = tmp_path / "ep00-lost-trophy"
    shutil.copytree(EP00, dst)
    return dst


def edit_json(directory: Path, rel: str, fn) -> None:
    p = directory / rel
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def codes(pkg) -> set[str]:
    return {i.code for i in pkg.issues if i.level == "error"}


@pytest.fixture
def pkg_ep00():
    return load_package(EP00)


@pytest.fixture
def rv5(pkg_ep00):
    return pkg_ep00.variants[5]


@pytest.fixture
def rv4(pkg_ep00):
    return pkg_ep00.variants[4]
