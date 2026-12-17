"""자원 표본기는 구간이 아주 짧아도(--idle-sec 1) 0 으로 나누거나 빈 목록에서 실패하지 않는다."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "ops"))
import measure_resources  # noqa: E402


@pytest.mark.parametrize("samples_before_finish", [False, True])
def test_sampler_handles_very_short_window(samples_before_finish):
    s = measure_resources.Sampler({"self": os.getpid()})
    if samples_before_finish:
        s.start()
    else:
        s.start()
        s.stop_ev.set()
    out = s.finish()["self"]
    assert out["rss_mb_peak"] > 0 and out["cpu_pct_one_core_peak_1s"] >= 0
