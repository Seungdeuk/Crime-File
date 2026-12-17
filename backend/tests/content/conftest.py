"""Phase 5 콘텐츠 호환성 테스트 공통 도구. 합성 콘텐츠(tools/synthetic)와 EP.00 만 쓴다.

산출물은 pytest 임시 폴더에 만든다. 게임 진행 도구는 tests/e2e 의 공개 API 하네스를 가져다 쓴다.
"""
import re
import sys
from pathlib import Path

import pytest

from tests.e2e.harness import Env, Leaks

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tools" / "synthetic"))

import generate  # noqa: E402
import images  # noqa: E402

_PUBLIC_CATEGORY = re.compile(r'"category":\s*"(?:red_herring|macguffin)"')
_FILE_PATH = re.compile(r"(?:private|public)/[\w\-./]+\.(?:png|jpe?g|webp)", re.I)


class ContentLeaks(Leaks):
    """e2e 센티널 검사 + 합성 콘텐츠의 내부 증거·개인 정보 ID, JPG/WebP 파일 경로 노출 검사."""

    def _revealed(self) -> bool:
        return bool(self.g.scen["options"].get("revealAllEvidenceAfterGame")) and self.g.row()["status"] == "FINISHED"

    def check(self, p, path, text, ctype):
        # 종료 후 작가가 공개한 분류 값(evidenceNotes.category)만 금지 조각 검사에서 뺀다. 그 밖의 위치·종료 전에는 그대로 검사한다.
        super().check(p, path, _PUBLIC_CATEGORY.sub('"category":"-"', text) if self._revealed() else text, ctype)
        if "json" not in ctype:
            return
        for frag in ("evx-", "pux-"):
            assert frag not in text, f"leak: internal id {frag}* in {path}"
        assert not _FILE_PATH.search(text), f"leak: file path in {path}"

    def viewable(self, p):
        # 종료 후 전체 증거 공개를 켠 시나리오만, FINISHED 에서 모든 증거가 열람 대상이다
        if self._revealed():
            return {e["id"] for e in self.g.variant["evidence"]}
        return super().viewable(p)


@pytest.fixture(scope="session")
def gen_root(tmp_path_factory):
    """브라우저가 필요 없는 시나리오 세 개."""
    out = tmp_path_factory.mktemp("syn")
    for name in ("syn-defense", "syn-noimage", "syn-bulk", "syn-reveal"):
        generate.build_one(out, name, "normal", None)
    return out


@pytest.fixture(scope="session")
def hires_root(tmp_path_factory):
    browser = images.find_browser()
    if browser is None:
        pytest.skip("Chrome/Edge 가 없어 JPG/WebP 합성 이미지를 만들 수 없음 (미검증)")
    out = tmp_path_factory.mktemp("syn-hi")
    generate.build_one(out, "syn-hires", "normal", browser)
    return out


@pytest.fixture
def make_env(tmp_path):
    made: list[Env] = []

    def _mk(root: Path) -> Env:
        # 시계가 멈춘 ManualClock 이라 분당 쓰기 제한 창이 흐르지 않는다. 제한 자체는 다른 테스트가 다룬다.
        return Env(tmp_path, root, registry=made, db=f"c{len(made)}.db", game_write_limit_per_min=10_000)

    yield _mk
    for e in made:
        e.close()
