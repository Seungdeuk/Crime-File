"""단일 프로세스용 오프라인 판정. 정답·사례 번호를 입력받지 않는다."""
from collections import defaultdict
from unittest.mock import patch
import re
import unicodedata

from baseline import loader, require

def normalize(value):
    return ''.join(unicodedata.normalize('NFC', value).split())

def additional(scenario, variant):
    flags=set()
    public=normalize(scenario['publicSynopsis'])
    for role in variant['roles'].values():
        for line in role.get('secrets', []):
            secret=normalize(line)
            if len(secret)>=16 and secret in public:
                flags.add(('PRIVATE_LEAK','publicSynopsis'))
        places=defaultdict(set)
        for entry in role.get('timeline', []):
            at=entry['time']
            if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', at):
                continue
            place=normalize(entry.get('place') or '')
            if place:
                places[at].add(place)
        if any(len(ps)>1 for ps in places.values()):
            flags.add(('TIME_OVERLAP','timeline'))
    return flags

def classic(folder,s,v):
    # 원본 패키지의 자산만 사용하고 변형 JSON은 디스크에 쓰지 않는다.
    def memory(path,label,issues):
        require(path.parent==folder or path.parent==folder/'variants')
        return s if path.name=='scenario.json' else v
    with patch.object(loader,'_read_json',memory):
        pkg=loader.load_package(folder,check_asset_files=True,lint=True)
    out=set()
    for err in pkg.errors:
        loc=err.path.partition(':')[2]
        if loc.startswith('locations(') and loc.endswith('.mapArea'):
            loc='mapArea'
        elif loc.startswith('rounds['):
            loc='rounds'
        elif '.relations[' in loc:
            loc='relations'
        elif '.timeline[' in loc:
            loc='timeline'
        elif loc.startswith('solution.endings'):
            loc='endings'
        elif loc!='estimatedMinutes':
            loc='other'
        out.add((err.code,loc))
    return out

