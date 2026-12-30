"""제작 환경의 발췌 목록과 승인된 로컬 응답만 처리한다. 원문·진단은 표준 출력에 남기지 않는다."""
import argparse
import json
from pathlib import Path
from hashlib import sha256
from review import inspect_package, Budget, MODEL, PROMPT_VERSION

def local(folder,players,selection,mode,replay=None):
    s=json.loads((folder/'scenario.json').read_bytes())
    v=json.loads((folder/'variants'/f'{players}.json').read_bytes())
    def reply(body):
        artifact=json.loads(replay.read_bytes())
        if sha256(json.dumps(body,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!=artifact['request_sha256']:
            raise ValueError('불일치')
        return artifact['response']
    result,locations=inspect_package(folder,s,v,selection['paths'],mode,Budget(1),
                                     reply if replay else None,selection.get('exceptions',[]))
    return dict(status=result.state,held=result.held,model=MODEL,prompt=PROMPT_VERSION,
                diagnostics=sorted(result.flags),locations=locations,
                notes=[x.model_dump() for x in result.notes],api_calls=0,local_ms=result.elapsed_ms)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    parser.add_argument('players',type=int,choices=[4,5,6])
    parser.add_argument('selection',type=Path)
    parser.add_argument('--mode',choices=['extended','llm','hybrid'],default='hybrid')
    parser.add_argument('--replay',type=Path)
    parser.add_argument('--private-output',type=Path)
    args=parser.parse_args()
    try:
        report=local(args.package,args.players,json.loads(args.selection.read_bytes()),args.mode,args.replay)
        if args.private_output:
            target=args.private_output.resolve()
            import subprocess
            if (target.is_relative_to(args.package.resolve()) or
                target.is_relative_to(Path(__file__).resolve().parents[4]) or
                target.suffix!='.json' or
                subprocess.run(['git','-C',str(target.parent),'rev-parse','--is-inside-work-tree'],
                               capture_output=True).returncode==0):
                raise ValueError()
            with target.open('x',encoding='utf8') as stream:
                json.dump(report,stream,ensure_ascii=False,indent=2)
        print(report['status'],len(report['diagnostics']),'signals',report['held'],'deferred')
    except Exception:
        raise SystemExit('로컬 검토 입력 또는 비공개 출력 위치를 확인하세요.')

