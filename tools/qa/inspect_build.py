"""클라이언트 산출물과 승인된 패키지를 로컬 메모리에서 비교한다. 집계 외에는 출력하지 않는다."""
from pathlib import Path
import gzip
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.scenario.loader import load_package


def audit(path, site):
    package = load_package(path)
    if not package.ok or not (site / "index.html").is_file():
        raise ValueError
    bodies = set()
    answers = set()
    for rv in package.variants.values():
        sol = rv.solution
        bodies.update([sol.motive, *sol.truth, *sol.endings.values()])
        bodies.update(k.explanation for k in sol.keyEvidence)
        for c in rv.characters:
            r = c.role
            bodies.update([*r.secrets, *r.knownFacts, *r.fullScript, r.culpritBrief])
        for puzzle in rv.puzzles:
            answers.update(puzzle.answers)
            bodies.update(puzzle.explanation)
    bodies = {s for s in bodies if s and len(s) >= 12}
    private = {hashlib.sha256(f.read_bytes()).digest() for f in (path / "assets/private").rglob("*") if f.is_file()}
    text = []
    assets = other = js = css = fonts = zipped = 0
    for f in site.rglob("*"):
        if not f.is_file():
            continue
        blob = f.read_bytes()
        assets += int(hashlib.sha256(blob).digest() in private)
        ext = f.suffix.lower()
        if ext in {".js", ".css", ".html", ".json", ".map", ".svg", ".txt"}:
            text.append(blob.decode("utf-8"))
        if ext in {".db", ".sqlite", ".sqlite3", ".zip", ".map", ".py"}:
            other += 1
        if ext in {".js", ".css"}:
            zipped += len(gzip.compress(blob))
        if ext == ".js":
            js += len(blob)
        elif ext == ".css":
            css += len(blob)
        elif ext in {".woff", ".woff2"}:
            fonts += len(blob)
    if not js or not css:
        raise ValueError
    bundle = "\n".join(text)
    matches = sum(any(json.dumps(s, ensure_ascii=ascii_only)[1:-1] in bundle for ascii_only in [True, False])
                  for s in bodies)
    literals = sum(any(q + s + q in bundle for q in ('"', "'", "`")) for s in answers)
    return {"JS": js, "CSS": css, "JS+CSS gzip": zipped, "fonts": fonts,
            "장문 표본": len(bodies), "정답 리터럴 표본": len(answers), "비공개 자산 표본": len(private),
            "본문 일치": matches, "정답 리터럴 일치": literals, "비공개 자산 일치": assets, "제외 대상 파일": other}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = audit(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception:
        sys.exit("검사 실패. 패키지와 빌드를 확인하세요.")
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(int(any(result[k] for k in ("본문 일치", "정답 리터럴 일치", "비공개 자산 일치", "제외 대상 파일"))))
