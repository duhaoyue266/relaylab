"""Single administrator, single ASGI worker. No browser credential forwarding."""
import asyncio,hashlib,hmac,json,os,secrets,time
from pathlib import Path
from fastapi.responses import HTMLResponse,JSONResponse

def derive(password,salt):
    return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864,dklen=32)

def make_record(password):
    if len(password)<16:raise ValueError('Password too short')
    salt=secrets.token_bytes(16)
    return json.dumps(dict(salt=salt.hex(),digest=derive(password,salt).hex()))

class Access:
    def __init__(self,path,origin,prefix):
        self.origin=origin
        self.prefix=prefix
        self.cookies={}
        self.failures=[]
        self.cookie='__Secure-RelayLabSession'
        self.lock=asyncio.Lock()
        settings=json.loads(Path(path).read_text())
        self.salt=bytes.fromhex(settings['salt'])
        self.digest=bytes.fromhex(settings['digest'])
        self.html=(Path(__file__).resolve().parents[1]/'login.html').read_text(encoding='utf-8-sig')
    async def handle(self,req):
        page=req.url.path
        now=time.monotonic()
        self.cookies={k:t for k,t in self.cookies.items() if t>now}
        sid=req.cookies.get(self.cookie,'')
        if req.method!='GET' and req.headers.get('origin')!=self.origin:return JSONResponse({},403)
        if page=='/login' and req.method=='POST':
            if not req.headers.get('content-length','').isdigit() or int(req.headers['content-length'])>4096:return JSONResponse({},413)
            try:
                x=await req.json()
                name,password=x['username'],x['password']
                if not isinstance(password,str) or len(password)>256:raise ValueError()
            except Exception:return JSONResponse({},400)
            async with self.lock:
                self.failures=[t for t in self.failures if t>time.monotonic()-60]
                if len(self.failures)>=8:return JSONResponse({},429)
                actual=await asyncio.to_thread(derive,password,self.salt)
                if not hmac.compare_digest(actual,self.digest) or name!='admin':
                    self.failures.append(time.monotonic())
                    return JSONResponse({},401)
                self.cookies.pop(sid,None)
                while len(self.cookies)>=8:self.cookies.pop(next(iter(self.cookies)))
                sid=secrets.token_urlsafe(40)
                self.cookies[sid]=time.monotonic()+8*3600
                res=JSONResponse({'ok':True})
                res.set_cookie(self.cookie,sid,httponly=True,secure=True,samesite='strict',path=self.prefix+'/',max_age=28800)
                return res
        if page=='/logout' and req.method=='POST':
            self.cookies.pop(sid,None)
            res=JSONResponse({})
            res.delete_cookie(self.cookie,path=self.prefix+'/',secure=True,httponly=True,samesite='strict')
            return res
        if sid in self.cookies or (req.method=='GET' and page=='/favicon.ico'):return None
        if page=='/' and req.method=='GET':return HTMLResponse(self.html)
        return JSONResponse({'detail':'登录已过期，请重新登录'},401)

def deployed():
    origin=os.getenv('RELAYLAB_ORIGIN')
    if not origin:return None
    if not origin.startswith('https://'):raise RuntimeError('HTTPS origin required')
    return Access(os.environ['RELAYLAB_ADMIN_FILE'],origin,os.getenv('RELAYLAB_PREFIX',''))
