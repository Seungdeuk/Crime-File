"""EP.00 이 규격대로 로딩되고 병합이 의도대로 되는지."""
from app.scenario.issues import has_errors
from app.scenario.loader import load_package
from tests.conftest import EP00


def test_ep00_loads_without_issues():
    pkg = load_package(EP00)
    assert pkg.issues == []
    assert sorted(pkg.variants) == [4, 5, 6]


def test_cast_and_culprit_per_variant(pkg_ep00):
    culprits = {n: rv.solution.culpritId for n, rv in pkg_ep00.variants.items()}
    assert culprits == {4: "host", 5: "runnerup", 6: "regular"}
    for n, rv in pkg_ep00.variants.items():
        assert len(rv.characters) == n
        assert [c.id for c in rv.characters if c.role.isCulprit] == [rv.solution.culpritId]


def test_round_patches_applied(pkg_ep00):
    rv4, rv6 = pkg_ep00.variants[4], pkg_ep00.variants[6]
    r = {x.id: x for x in rv4.rounds}
    assert r["r-inv1"].investigation.charges == 3 and r["r-talk2"].durationSec == 120
    r6 = {x.id: x for x in rv6.rounds}
    assert r6["r-inv2"].investigation.charges == 3 and r6["r-inv2"].durationSec == 120
    # 공통 정의는 패치에 영향받지 않는다
    base = {x.id: x for x in pkg_ep00.scenario.rounds}
    assert base["r-inv1"].investigation.charges == 2 and base["r-talk2"].durationSec == 150


def test_character_patch_applied(pkg_ep00):
    assert "단골" in pkg_ep00.variants[6].character("owner").publicBio
    assert pkg_ep00.variants[5].character("owner").publicBio == pkg_ep00.scenario.characters[0].publicBio


def test_hash_stable_and_distinct(pkg_ep00):
    again = load_package(EP00)
    for n in (4, 5, 6):
        assert pkg_ep00.variants[n].hash == again.variants[n].hash
    assert len({rv.hash for rv in pkg_ep00.variants.values()}) == 3


def test_no_errors_flag(pkg_ep00):
    assert not has_errors(pkg_ep00.issues)
