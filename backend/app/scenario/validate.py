"""시나리오 검증 CLI.

    python -m app.scenario.validate                      # SCENARIO_DIR(또는 기본 경로)의 모든 시나리오
    python -m app.scenario.validate 경로 [경로 ...]        # 시나리오 폴더, 또는 시나리오 폴더들이 들어 있는 상위 폴더
    python -m app.scenario.validate 경로 --json           # 기계가 읽는 JSON 출력
    python -m app.scenario.validate 경로 --no-assets      # 자산 파일 존재 검사 생략 (경로 규칙 검사는 유지)
    python -m app.scenario.validate 경로 --no-lint        # 린트 경고 끄기
    python -m app.scenario.validate 경로 --info           # 정보(info) 수준 권장 사항도 출력

종료 코드: 0 = 오류 없음, 1 = 오류 있음, 2 = 검증할 시나리오가 없음.
출력에는 ID와 경로만 나오며 시나리오 본문(정답·비밀)은 출력하지 않는다.
"""
import argparse
import json
import sys
from pathlib import Path

from ..config import scenario_roots
from .loader import Package, load_catalog


def _summary(pkg: Package) -> str:
    if pkg.scenario is None:
        return pkg.directory.name
    players = "·".join(str(n) for n in sorted(pkg.variants)) or "-"
    return f"{pkg.scenario.id}  (EP.{pkg.scenario.episode:02d}, Variant 로딩: {players}인)"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m app.scenario.validate", description="CRIME FILE 시나리오 검증기")
    ap.add_argument("paths", nargs="*", help="시나리오 폴더 또는 그 상위 폴더 (생략 시 SCENARIO_DIR / 기본 경로)")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    ap.add_argument("--no-assets", action="store_true", help="자산 파일 존재 검사 생략")
    ap.add_argument("--no-lint", action="store_true", help="린트 경고 생략")
    ap.add_argument("--info", action="store_true", help="정보(info) 수준 권장 사항도 출력 (오류·경고 집계에는 포함되지 않음)")
    args = ap.parse_args(argv)

    roots = [Path(p) for p in args.paths] if args.paths else scenario_roots()
    missing = [r for r in roots if not r.exists()]
    if missing:
        print(f"경로가 존재하지 않습니다 ({len(missing)}개). SCENARIO_DIR/인자를 확인하세요: " + ", ".join(r.name or str(r) for r in missing), file=sys.stderr)
        return 2
    cat = load_catalog(roots, check_asset_files=not args.no_assets, lint=not args.no_lint)

    if not cat.packages and not cat.announcements:
        print("검증할 시나리오를 찾지 못했습니다. (확인한 경로 수: " + str(len(roots)) + ")", file=sys.stderr)
        return 2

    card_issues = [i for a in cat.announcements for i in a.issues]
    n_err = sum(len(p.errors) for p in cat.packages) + len(cat.issues) + sum(i.level == "error" for i in card_issues)
    n_warn = sum(len(p.warnings) for p in cat.packages) + sum(i.level == "warning" for i in card_issues)

    if args.json:
        out = {
            "ok": cat.ok,
            "scenarios": [
                {"directory": p.directory.name, "id": p.scenario.id if p.scenario else None,
                 "variants": sorted(p.variants), "issues": [i.to_dict() for i in p.issues],
                 "infos": [i.to_dict() for i in p.infos]}
                for p in cat.packages
            ],
            "catalogIssues": [i.to_dict() for i in cat.issues],
            "announcements": [
                {"directory": a.directory.name, "id": a.announcement.id if a.announcement else None, "issues": [i.to_dict() for i in a.issues]}
                for a in cat.announcements
            ],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for p in cat.packages:
            mark = "OK  " if p.ok else "FAIL"
            print(f"[{mark}] {_summary(p)}")
            for i in p.issues:
                print("   " + i.format())
            if args.info:
                for i in p.infos:
                    print(f"   [정보] {i.code} {i.path}: {i.message}")
        for a in cat.announcements:
            name = a.announcement.id if a.announcement else a.directory.name
            print(f"[{'OK  ' if a.ok else 'FAIL'}] {name}  (제작 예정)")
            for i in a.issues:
                print("   " + i.format())
        for i in cat.issues:
            print(i.format())
        cards = f" · 제작 예정 {len(cat.announcements)}개" if cat.announcements else ""
        print(f"\n시나리오 {len(cat.packages)}개{cards} · 오류 {n_err}개 · 경고 {n_warn}개")
    return 0 if cat.ok else 1


if __name__ == "__main__":
    sys.exit(main())
