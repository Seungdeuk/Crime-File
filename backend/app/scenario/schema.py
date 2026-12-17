"""JSON Schema 와 필드 레퍼런스를 모델에서 생성한다.

    python -m app.scenario.schema            # docs/ 갱신
    python -m app.scenario.schema --check    # 최신인지 검사 (다르면 종료코드 1)
"""
import argparse
import json
import sys
from pathlib import Path

from ..config import REPO_ROOT
from .docgen import BEGIN, END, render_field_reference, replace_block
from .models import Scenario, Variant

DOCS = REPO_ROOT / "docs"


def build_outputs() -> dict[Path, str]:
    out: dict[Path, str] = {}
    for name, model, title in (
        ("scenario.schema.json", Scenario, "CRIME FILE scenario.json"),
        ("variant.schema.json", Variant, "CRIME FILE variants/<N>.json"),
    ):
        schema = model.model_json_schema(by_alias=True)
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["title"] = title
        out[DOCS / name] = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
    guide = DOCS / "SCENARIO_GUIDE.md"
    if guide.exists():
        text = guide.read_text(encoding="utf-8")
        if BEGIN in text and END in text:
            out[guide] = replace_block(text, render_field_reference())
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="파일을 쓰지 않고 최신 여부만 검사")
    args = ap.parse_args(argv)
    outputs = build_outputs()
    stale = []
    for path, content in outputs.items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != content:
            stale.append(path)
            if not args.check:
                path.write_text(content, encoding="utf-8", newline="\n")
    if args.check:
        for p in stale:
            print(f"오래됨: {p.relative_to(REPO_ROOT)}")
        return 1 if stale else 0
    for p in outputs:
        print(("갱신: " if p in stale else "최신: ") + str(p.relative_to(REPO_ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
