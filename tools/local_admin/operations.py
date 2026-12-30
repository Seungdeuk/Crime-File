"""별도 Cloud Run 관리자 서비스 전용. 로컬 OTP와 게임 인증을 받지 않는다."""
import os,re,time,json,hashlib
from pathlib import Path
import jwt,psycopg
from starlette.concurrency import run_in_threadpool
from server import Access, create

class Operations:
    def __init__(self,host,audience,allow,dsn):
        if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',host) or not re.fullmatch(
                r'/projects/[0-9]+/locations/[a-z0-9-]+/services/[a-z0-9-]+',audience):
            raise ValueError('관리자 주소 설정 오류')
        self.host=host
        self.origin='https://'+host
        self.audience=audience
        self.allow=Path(allow)
        self.dsn=dsn
        self.jwks=jwt.PyJWKClient('https://www.gstatic.com/iap/verify/public_key-jwk',timeout=4)

    def verify(self,token):
        key=self.jwks.get_signing_key_from_jwt(token).key
        claims=jwt.decode(token,key,algorithms=['ES256'],audience=self.audience,
            issuer='https://cloud.google.com/iap',options={'require':['sub','iat','exp','aud','iss'],'strict_aud':True})
        if not 0<claims['exp']-claims['iat']<=660:
            raise ValueError()
        allowed=self.allow.read_text(encoding='utf8').splitlines()
        if not claims['sub'] or claims['sub'] not in allowed:
            return 0
        return max(0,int(claims['exp']-time.time()))

    async def authorize(self,req):
        if req.url.scheme!='https' or req.headers.get('host')!=self.host:
            return 403
        if req.method not in ('GET','HEAD') and req.headers.get('origin')!=self.origin:
            return 403
        tokens=req.headers.getlist('x-goog-iap-jwt-assertion')
        if len(tokens)!=1 or len(tokens[0])>8192:
            return 401
        try:
            req.state.ttl=await run_in_threadpool(self.verify,tokens[0])
            return 200 if req.state.ttl else 403
        except Exception:
            return 401

    def quality(self,split):
        raw=(Path(__file__).resolve().with_name('quality.json')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!='c6b176ad52f81f0c0886c206954c0825916eaa6ec9842f72d697b28f74d4dc46':
            raise ValueError()
        return json.loads(raw)[split]

    def summary(self,days,episode,version,seats):
        if days=='90' or version!='all':
            return {'status':'empty','asof':None,'health':'unsupported'}
        with psycopg.connect(self.dsn,connect_timeout=4) as c:
            c.execute('SET TRANSACTION READ ONLY')
            c.execute("SET LOCAL statement_timeout='3s'")
            enabled,failed,last,gaps,failures,data=c.execute('SELECT * FROM cf_stats.latest').fetchone()
        state=('paused' if not enabled else 'failed' if failed else 'pending' if not last else
               'stale' if time.time()*1000-last>3.25*3600000 else 'ok')
        result=(data or {}).get(f'{days}/{episode}/{seats}',dict(status='empty',asof=last))
        return dict(result,health=state,gaps=gaps,failures=failures)

def factory():
    config=Operations(*(os.environ['CF_'+k] for k in ['ADMIN_HOST','IAP_AUDIENCE','ALLOW_FILE','DASHBOARD_DSN']))
    return create(Access(),ops=config)
