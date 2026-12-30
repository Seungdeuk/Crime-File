"""운영 사본의 읽기 전용 지문. 원문과 개별 자산 경로는 기록하지 않는다."""
from pathlib import Path
from hashlib import sha256, md5
from base64 import b64encode
import os, sys, json, time, platform
from collections import Counter
import pydantic

HERE = Path(__file__).resolve().parent
BACK = HERE.parents[1] / 'backend'
sys.path.insert(0, str(BACK))
from app.scenario import loader

SPLITS = {'dev': ('ep02', 'supper'), 'final': ('wedding', 'broadcast')}
SIZES = {'ep02':4, 'wedding':4, 'supper':5, 'broadcast':5}

def require(test, msg='기준선 불일치'):
    if not test:
        raise RuntimeError(msg)

def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(',',':')).encode()).hexdigest()

def source():
    p = Path(os.environ['CF_OFFLINE_PACKAGES']).resolve(strict=True)
    require(set(x.name for x in p.iterdir()) == set(SIZES))
    return p

def inputs(p):
    return (json.loads((p/'scenario.json').read_bytes()),
            json.loads((p/'variants'/f'{SIZES[p.name]}.json').read_bytes()))

def snapshot(root):
    entries = {}
    packages = {}
    for name in SIZES:
        sub = {}
        for f in (root/name).rglob('*'):
            require(not f.is_symlink() and not f.is_junction() and f.resolve().is_relative_to(root))
            if f.is_file():
                data = f.read_bytes()
                sub[f.relative_to(root/name).as_posix()] = (len(data), b64encode(md5(data,usedforsecurity=False).digest()).decode(),sha256(data).hexdigest())
        entries.update({name+'/'+k:v for k,v in sub.items()})
        packages[name] = dict(files=len(sub), hash=digest(sub))
    rules = {f.name:sha256(f.read_bytes()).hexdigest() for f in (BACK/'app/scenario').glob('*.py')}
    return dict(bundle=digest(entries), packages=packages, validator=digest(rules),
                python=platform.python_version(),pydantic=pydantic.__version__)

def write(path, data):
    with open(path, 'x', encoding='utf8') as out:
        json.dump(data,out,indent=2,ensure_ascii=False)

if __name__ == '__main__':
    root=source()
    snap=snapshot(root)
    stats={}
    for name in SIZES:
        t=time.perf_counter()
        package=loader.load_package(root/name)
        stats[name]=dict(ms=round((time.perf_counter()-t)*1000,2),errors=len(package.errors),
            warnings=dict(Counter(i.code for i in package.warnings)),info=len(package.infos))
        require(package.ok and set(package.variants)=={SIZES[name]})
    write(sys.argv[1],dict(snapshot=snap,original=stats))
    print(snap['bundle'],stats)
