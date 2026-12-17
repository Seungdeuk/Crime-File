"""합성 시나리오(syn-location)의 짧은 타이머 변형을 임시 폴더에 만든다 (본편·EP.00 미사용).
usage: python make_scenarios.py <outdir>   -> outdir/syn-location(모든 라운드 5초), outdir/syn-slow(r-brief 5초, 나머지 600초)
backend/tests/realserver/conftest.py 의 build_scenarios 를 그대로 재사용한다."""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests" / "realserver"))
from conftest import build_scenarios  # noqa: E402

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    build_scenarios(out)
    print(out)
