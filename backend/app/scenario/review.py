"""시나리오 1개를 읽어 구조와 검토 신호만 집계한다. 원문·인물·경로는 출력하지 않는다."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

from .loader import load_package
from .models import ResolvedVariant

MANUAL = (
    "각 인물의 동기·관계가 본인의 행동과 맞는가",
    "행적·알리바이·대면 질문에 대한 무고한 인물의 답변이 양립하는가",
    "첫 조사만으로 결론이 확정되거나 범인의 방어가 불가능해지지 않는가",
    "두 번째 조사에서 이전 단서의 해석이 납득할 만하게 바뀌는가",
    "핵심 반전이나 단서 하나를 빼도 독립된 근거로 대안을 배제할 수 있는가",
    "다른 사람을 범인으로 가정했을 때 모든 단서와 양립할 수 없는가",
    "오도 단서와 복선이 해설에서 회수되는가",
    "조사 분담에 실패해도 토론에 필요한 근거가 남는가",
    "퍼즐을 발견한 사람이 접근 가능한 정보만으로 시간 안에 풀 수 있는가",
)


def budget(rv: ResolvedVariant, ids: set[str], people: int, *, limit=20000):
    """모든 대상의 직접 획득 가능성. 퍼즐은 풀었다고 가정하고 자동 공개는 제외한다.

    같은 장소를 한 명이 두 번 방문하지 못한다. 장소별 방문 수가 인원 이하이고
    총 방문 수가 예산 이하면, 자리가 많은 사람부터 순환 배정할 수 있다.
    한 증거가 여러 회차에 걸치면 후보 회차를 분기하며 한도를 넘으면 미판정이다.
    """
    rounds = {r.id: r.investigation for r in rv.rounds if r.investigation}
    order = {r.id: i for i, r in enumerate(rv.rounds)}
    if len(ids) > 500:
        return None
    items = sorted((e for e in rv.evidence if e.id in ids), key=lambda e: len(e.availableRounds))
    if len(items) != len(ids):
        return None
    choices = {key: set() for key in rounds}
    solved = {eid: p for p in rv.puzzles for eid in p.rewards}

    def fits(rid):
        inv = rounds[rid]
        budget = people * inv.charges
        if inv.mode != "hotspot":
            return len(choices[rid]) <= budget
        counts = Counter(loc for loc, _ in choices[rid])
        visits = [(n + inv.objectsPerLocation - 1) // inv.objectsPerLocation for n in counts.values()]
        return max(visits, default=0) <= people and sum(visits) <= budget

    def assign(i):
        nonlocal limit
        if i == len(items):
            return True
        limit -= 1
        if limit < 0:
            return None
        e = items[i]
        for rid in e.availableRounds:
            inv = rounds[rid]
            if e.id in solved:
                puzzle = solved[e.id]
                if rid not in puzzle.discoverRounds:
                    continue
                can_solve = any(order[x] >= order[rid] for x in (puzzle.solveRounds or puzzle.discoverRounds))
                if not can_solve and not (puzzle.discussionAccess == "solve" and any(
                        r.type == "discussion" for r in rv.rounds[order[rid]+1:])):
                    continue
            item = (e.locationId, {"evidence": e.id, "location": None, "hotspot": e.hotspotId}[inv.mode])
            existing = item in choices[rid]
            choices[rid].add(item)
            result = fits(rid) and assign(i + 1)
            if not existing:
                choices[rid].remove(item)
            if result is not False:
                return result
        return False

    return assign(0)


def cut_count(graph):
    """해설 연결을 무방향으로 보고 노드 1개 제거로 연결 성분이 늘어나는 횟수."""
    def components(skip=None):
        remaining = set(graph) - {skip}
        count = 0
        while remaining:
            count += 1
            todo = [remaining.pop()]
            while todo:
                other = remaining.intersection(graph[todo.pop()])
                remaining.difference_update(other)
                todo.extend(other)
        return count

    base = components()
    return sum(components(k) > base for k in graph)


def analyze(rv):
    key = {k.evidenceId for k in rv.solution.keyEvidence}
    optional = {e.id for e in rv.evidence if not e.mandatory}
    first = next((r.id for r in rv.rounds if r.investigation), None)
    notes = rv.solution.evidenceNotes
    graph = {e.id: set() for e in rv.evidence}
    for eid, note in notes.items():
        for linked in note.links:
            graph[eid].add(linked)
            graph[linked].add(eid)
    timelines = [c.role.timeline for c in rv.characters] + [rv.solution.timeline]
    reverse = 0
    for times in timelines:
        exact = [x.time for x in times if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", x.time)]
        reverse += sum(a > b for a, b in zip(exact, exact[1:]))
    return {
        "인원": rv.players,
        "가정": "완전 분담·공유와 퍼즐 성공을 가정한 조사 한도. 정답 추론 가능 여부는 별도 검토",
        "전체 직접 획득 가능": budget(rv, set(graph), rv.players),
        "핵심 직접 획득 가능": budget(rv, key, rv.players),
        "자동 공개 외 핵심 한 명 이탈 시 획득 가능": budget(rv, key & optional, rv.players - 1),
        "첫 조사에서 접근 가능한 해설 핵심 수": sum(e.id in key and first in e.availableRounds for e in rv.evidence),
        "해설 누락 수": len(graph.keys() - notes.keys()),
        "해설 연결 분리점 수": cut_count(graph) if notes and len(graph) <= 500 else None,
        "시각 역순 후보 수": reverse,
        "퍼즐에 의존하는 핵심 수": len(key.intersection(e for p in rv.puzzles for e in p.rewards)),
        "역할별 답변 지침 미작성 수": sum(not c.role.answerGuide for c in rv.characters),
    }


def review(path):
    pkg = load_package(path)
    return {"구조 오류": len(pkg.errors), "제작 경고": len(pkg.warnings),
            "참고": len(pkg.infos), "조사 분석": [analyze(v) for v in pkg.variants.values()] if pkg.ok else [],
            "의미 검수 대기": list(MANUAL)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    try:
        report = review(args.package)
    except Exception:
        print("검수 불가. 패키지와 실행 환경을 확인하세요.", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["구조 오류"]))


if __name__ == "__main__":
    sys.exit(main())
