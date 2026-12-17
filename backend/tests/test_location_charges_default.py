"""location 모드의 기본 charges(2)와 evidence 모드의 charges 필수 규칙 (DESIGN 19.10)."""
import pytest
from pydantic import ValidationError

from app.scenario.models import Investigation


def test_location_mode_defaults_to_two():
    assert Investigation(mode="location", locations=["a", "b", "c"]).charges == 2


def test_location_mode_explicit_charges_kept():
    assert Investigation(mode="location", charges=3, locations=["a"]).charges == 3


def test_evidence_mode_still_requires_charges():
    with pytest.raises(ValidationError):
        Investigation(locations=["a"])
    with pytest.raises(ValidationError):
        Investigation(mode="evidence", locations=["a"])


def test_omitted_and_explicit_two_are_the_same_data():
    a = Investigation(mode="location", locations=["a"])
    b = Investigation(mode="location", charges=2, locations=["a"])
    assert a.model_dump(exclude_defaults=True) == b.model_dump(exclude_defaults=True)
