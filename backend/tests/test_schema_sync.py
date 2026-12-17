"""생성된 JSON Schema / 필드표가 모델과 같은지 (모델을 고치고 재생성을 잊으면 실패)."""
import json

from app.scenario import schema
from app.scenario.models import Scenario


def test_generated_docs_up_to_date():
    assert schema.main(["--check"]) == 0


def test_schema_content():
    s = json.loads((schema.DOCS / "scenario.schema.json").read_text(encoding="utf-8"))
    assert s["additionalProperties"] is False and "rounds" in s["properties"]
    assert s == {**Scenario.model_json_schema(by_alias=True), "$schema": s["$schema"], "title": s["title"]}


def test_guide_covers_every_model_field():
    guide = (schema.DOCS / "SCENARIO_GUIDE.md").read_text(encoding="utf-8")
    for key in ("mandatoryRevealBy", "privateUpdates", "visibleFromRound", "roundPatches", "culpritBrief", "durationSec", "availableRounds"):
        assert f"`{key}`" in guide
