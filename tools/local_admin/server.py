"""로컬 합성 전용. 게임 앱, 운영 DB, 환경변수, 네트워크 클라이언트와 분리."""
from collections import deque, Counter
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs
import json, sys, secrets, time, hashlib, webbrowser, threading
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE/'tools/local_metrics'))
import dashboard_data
from comparison import project, EXPERIMENTS

WEB=BASE/'frontend/dist-admin'
RECORDS=Path(__file__).resolve().parent
COOKIE='__Host-cf_local_admin'
TTL=1800

def quality(split):
    raw=(RECORDS/'quality.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!='c6b176ad52f81f0c0886c206954c0825916eaa6ec9842f72d697b28f74d4dc46':
        raise ValueError('통계 변경')
    return json.loads(raw)[split]

class Access:
    def __init__(self):
        self.audit=deque(maxlen=200)
        self.attempts=deque()
        self.rotate()

    def rotate(self):
        self.ticket=secrets.token_urlsafe(18)
        self.issued=time.monotonic()
        self.session=None
        self.expires=0
        self.allowed=True

    def revoke(self):
        self.allowed=False
        self.ticket=None
        self.session=None

    def status(self,value):
        if not self.allowed:
            return 403
        if not value or not self.session or time.monotonic()>=self.expires:
            return 401
        return 200 if secrets.compare_digest(value.encode(),self.session.encode()) else 403

    def login(self,value):
        now=time.monotonic()
        while self.attempts and now-self.attempts[0]>=60:
            self.attempts.popleft()
        if len(self.attempts)>=6:
            return 429
        self.attempts.append(now)
        if not self.allowed or not self.ticket or now-self.issued>=300 or not secrets.compare_digest(value.encode(),self.ticket.encode()):
            return 403
        self.ticket=None
        self.session=secrets.token_urlsafe(32)
        self.expires=now+TTL
        return 200

def create(access,port=19368,source=None,*,ops=None):
    origin=ops.origin if ops else f'http://127.0.0.1:{port}'
    app=FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
    data=dashboard_data.demo() if source is None and not ops else source

    @app.middleware('http')
    async def authorize(req: Request, call_next):
        path=req.url.path
        code=200
        if ops:
            code=await ops.authorize(req)
        elif req.client is None or req.client.host!='127.0.0.1' or req.headers.get('host')!=origin[7:]:
            code=403
        elif req.method not in ('GET','HEAD') and req.headers.get('origin')!=origin:
            code=403
        elif path!='/login':
            code=access.status(req.cookies.get(COOKIE,''))
        if code!=200:
            res=JSONResponse({'detail':'관리자 인증 필요'},status_code=code)
        else:
            try:
                res=await call_next(req)
            except Exception:
                res=JSONResponse({'detail':'집계 조회 실패'},503)
        if not path.startswith('/assets/'):
            category=path if path in ('/login','/logout','/api/summary','/api/quality','/') else 'other'
            access.audit.append((int(time.time()),category,res.status_code))
        res.headers.update({'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
            'Referrer-Policy':'same-origin','X-Frame-Options':'DENY',
            'Content-Security-Policy':"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:"})
        return res

    @app.get('/login')
    def form():
        if ops: return RedirectResponse("/",303)
        return HTMLResponse((Path(__file__).parent/'login.html').read_text('utf8'))

    @app.post('/login')
    async def login(req: Request):
        if ops: return JSONResponse({},403)
        if req.headers.get('content-type')!='application/x-www-form-urlencoded' or not 0<int(req.headers.get('content-length','0'))<=256:
            return JSONResponse({},400)
        params=parse_qs((await req.body()).decode())
        code=access.login(params.get('code',[''])[0])
        if code!=200:
            return HTMLResponse('인증 실패 또는 코드 만료. 뒤로 가서 확인하거나 관리자 실행 창을 다시 여세요.',code)
        res=RedirectResponse('/',303)
        res.set_cookie(COOKIE,access.session,httponly=True,secure=True,samesite='strict',max_age=TTL,path='/')
        return res

    @app.post('/logout')
    async def logout():
        if ops:
            return RedirectResponse('/?gcp-iap-mode=CLEAR_LOGIN_COOKIE',303)
        access.revoke()
        res=RedirectResponse('/login',303)
        res.delete_cookie(COOKIE,path='/',httponly=True,secure=True,samesite='strict')
        return res

    @app.get('/api/session')
    def session(req:Request):
        if ops: return {'expiresIn':req.state.ttl}
        return {'expiresIn':max(0, int(access.expires-time.monotonic()))}

    @app.get('/api/summary')
    def summary(days:Literal['7','30','90']='30',
                episode:Literal['all','ep02','wedding','supper','broadcast']='all',
                version:Literal['all','v1','v2']='all',seats:Literal['0','4','5']='0'):
        if ops: return ops.summary(days,episode,version,seats)
        return dashboard_data.report(data,int(days),episode,version,int(seats))

    @app.get('/api/quality')
    def performance(split:Literal['dev','final']='final'):
        return ops.quality(split) if ops else quality(split)

    @app.get('/')
    def index():
        if ops:
            return HTMLResponse((WEB/'index.html').read_text('utf8').replace('<html','<html data-ops="true"',1))
        return FileResponse(WEB/'index.html')

    from fastapi.staticfiles import StaticFiles
    app.mount('/assets',StaticFiles(directory=WEB/'assets'))
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=[ops.host if ops else '127.0.0.1'])
    return app

if __name__=='__main__':
    import uvicorn, socket
    if not sys.stdout.isatty():
        sys.exit('터미널 창에서 실행해 주세요.')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',19368))
        auth=Access()
        application=create(auth)
        auth.rotate()
        print('관리자 접속  http://127.0.0.1:19368/login')
        print('5분 안에 아래 일회용 코드를 입력하세요. 종료는 Ctrl+C입니다.')
        print(auth.ticket)
        threading.Timer(1.5,lambda:webbrowser.open('http://127.0.0.1:19368/login')).start()
        config=uvicorn.Config(application,access_log=False,proxy_headers=False)
        uvicorn.Server(config).run(sockets=[sock])

