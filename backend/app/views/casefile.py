"""사건 기록 DTO — 게임 중 다시 볼 수 있는 공개 정보. 시작하지 않은 라운드의 멘트·기록은 만들지 않는다."""
import json

from ..scenario.models import ResolvedVariant
from ..scenario.queries import round_index
from .game_dto import CaseFileDTO, CaseRecordDTO, CaseRoundDTO


def build_case_file(rv: ResolvedVariant, pkg, room) -> CaseFileDTO | None:
    current = room["round_index"]
    if room["status"] == "LOBBY" or pkg is None or current < 0:
        return None
    records = []
    for rec in rv.caseRecords:
        idx = 0 if rec.visibleFromRound is None else round_index(rv.rounds, rec.visibleFromRound)
        if idx is not None and current >= idx:
            records.append(CaseRecordDTO(title=rec.title, paragraphs=list(rec.paragraphs)))
    rounds = [CaseRoundDTO(roundIndex=i, title=r.title, mcText=r.mcText) for i, r in enumerate(rv.rounds) if i <= current]
    # 시작 때 저장한 값을 쓴다. 이 기능 이전에 시작한 방은 파일 값을 쓴다.
    synopsis = room["briefing_snapshot"] if room["briefing_snapshot"] is not None else pkg.scenario.publicSynopsis
    rules = json.loads(room["rules_snapshot"]) if room["rules_snapshot"] is not None else list(pkg.scenario.rules)
    return CaseFileDTO(synopsis=synopsis, rules=rules, records=records, rounds=rounds)
