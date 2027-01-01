"""Allowlisted summaries, expiring grants, channel history and automation API."""
import asyncio,hashlib,json,re,secrets,time,statistics
from fastapi import HTTPException,Request
from fastapi.responses import HTMLResponse,JSONResponse
from . import acceptance,limits

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def eligible(d):
    return bool(d.get('check') and not d.get('captureOnly') and d.get('models') and not d.get('pairStats'))

def summary(d,public=False):
    g=d['grade']
    out=dict(date=d['date'][:10],state=d['state'],mode=d['mode'],protocol=d['protocol'],
             score=g.get('points'),verdict=g['label'],coverage=g.get('coverage'),method=g.get('version'),
             parts=[dict(name=p['name'],earned=p['value'] if p.get('included',True) else None,weight=p['max'])
                    for p in g.get('parts',[]) if 'max' in p and 'value' in p])
    if not public:out.update(id=d['id'],model=d['models'][0],channel=d.get('channel'),attempts=len(d['rows']),
                             group=d.get('group'),businessScore=(d.get('businessResult') or {}).get('score'))
    return out

def profiles(reports,now=None):
    now=now or time.time()
    groups={}
    for d in reports:
        if not eligible(d) or d['mode']!='真实调用' or not d.get('channel') or not 0<=now-d.get('epoch',0)<30*86400:continue
        key=(d['channel'],d['models'][0],d['protocol'],'validation-9' if d.get('validationVersion') else d.get('version'),d.get('acceptance',{}).get('profile','auto'),d.get('business',{}).get('id'),d.get('perf',{}).get('ladder',False),d.get('perf',{}).get('hours',0))
        groups.setdefault(key,[]).append(d)
    results=[]
    for key,docs in groups.items():
        docs.sort(key=lambda d:d['epoch'],reverse=True)
        closed=[d for d in docs if d['state'] not in ('运行中','排队中','已取消')]
        scores=[d['grade']['points'] for d in closed if d['grade'].get('points')!=None]
        times=[d['performance']['base']['ttft'] for d in closed if d.get('performance',{}).get('base',{}).get('ttft')!=None]
        failures={}
        for d in closed:
            for r in d['rows']:
                msg=r.get('diagnosis')
                if msg and r.get('result')!='按预期拒绝':failures[msg]=failures.get(msg,0)+1
        results.append(dict(channel=key[0],model=key[1],protocol=key[2],version=key[3],profile=key[4],bank=key[5],
            ladder=key[6],hours=key[7],attempts=len(closed),scored=len(scores),passed=sum(d['grade']['label']=='合格' for d in closed),
            median=statistics.median(scores) if scores else None,ttft=statistics.median(times) if times else None,
            change=scores[0]-scores[1] if len(scores)>1 else None,errors=failures,
            aliases=sum(any(r.get('model_match') is False for r in d['rows']) for d in closed),
            billed=sum((d.get('settlements') or [{}])[-1].get('status')=='一致' for d in closed),
            recent=[summary(d) for d in docs[:10]]))
    return results

def authorized(db,req):
    header=req.headers.get('authorization','')
    if not re.fullmatch(r'Bearer rl_[A-Za-z0-9_-]{43}',header):return None
    row=db.execute("select id,scope from grants where kind='api' and secret=? and expires>? and revoked=0",
                   (digest(header[7:]),time.time())).fetchone()
    return row

async def body(req):
    if len(await req.body())>16384:raise HTTPException(413,'请求过大')
    try:
        data=await req.json()
        if isinstance(data,dict):return data
    except (ValueError,RecursionError):pass
    raise HTTPException(400,'需要 JSON 对象')

def register(app,db,active,reports,catalogue,start,root):
    db.execute("""create table if not exists grants(id text primary key,kind text,secret text unique,
        scope text,created integer,expires integer,revoked integer,data text)""")
    db.execute('create table if not exists api_requests(owner text,nonce text,signature text,result text,primary key(owner,nonce))')
    lock=asyncio.Lock()

    def purge():
        with db:db.execute("update grants set data=null,secret=null where expires<=? and secret is not null",(time.time(),))

    @app.get('/grants')
    async def listing():
        purge()
        return [dict(id=i,kind=k,scope=s,created=c,expires=e,revoked=bool(r)) for i,k,s,c,e,r in
                db.execute('select id,kind,scope,created,expires,revoked from grants order by rowid desc')]

    @app.post('/grants')
    async def manage(req:Request):
        x=await body(req)
        if x.get('action')=='revoke':
            if not isinstance(x.get('id'),str):raise HTTPException(400,'编号无效')
            with db:
                changed=db.execute('update grants set revoked=1,secret=null,data=null where id=?',(x['id'],))
                if not changed.rowcount:raise HTTPException(404,'记录不存在')
            return {'revoked':True}
        kind=x.get('kind')
        hours=x.get('hours')
        if kind not in ('share','api') or type(hours)!=int or hours not in ((1,24,168) if kind=='share' else (24,168,720)):
            raise HTTPException(400,'类型或有效期无效')
        data=None
        if kind=='share':
            d=next((d for d in await reports() if d['id']==x.get('report') and eligible(d)),None)
            if not d or d['state']!='已完成' or d['grade'].get('points') is None:raise HTTPException(409,'仅可分享已完成的评分报告')
            scope=d['id']
            data=summary(d,True)
            if x.get('action')=='preview':return data
        else:
            scope=x.get('scope','read')
            if scope not in ('read','run'):raise HTTPException(400,'权限无效')
        if x.get('action')!='create':raise HTTPException(400,'操作无效')
        purge()
        secret=('rl_' if kind=='api' else '')+secrets.token_urlsafe(32)
        ident=secrets.token_hex(12)
        created=int(time.time())
        expiry=created+hours*3600
        with db:db.execute('insert into grants values(?,?,?,?,?,?,0,?)',(ident,kind,digest(secret),scope,created,expiry,json.dumps(data)))
        return dict(id=ident,secret=secret,expires=expiry)

    @app.get('/share')
    async def page():
        return HTMLResponse((root/'share.html').read_text(encoding='utf-8-sig'))

    @app.post('/share/view')
    async def view(req:Request):
        x=await body(req)
        secret=x.get('secret')
        if not isinstance(secret,str) or not re.fullmatch('[A-Za-z0-9_-]{43}',secret):raise HTTPException(404,'链接不可用')
        purge()
        row=db.execute("select data,created,expires from grants where kind='share' and revoked=0 and expires>? and secret=?",
                       (time.time(),digest(secret))).fetchone()
        if not row:raise HTTPException(404,'链接不可用')
        return dict(snapshot=json.loads(row[0]),created=row[1],expires=row[2])

    @app.get('/profiles')
    async def channels():return profiles(await reports())

    @app.get('/v1/openapi.json')
    async def schema():
        from fastapi.openapi.utils import get_openapi
        doc=get_openapi(title='RelayLab',version='1.0.0',routes=[route for route in app.routes if route.path.startswith('/v1/')])
        doc.setdefault('components',{})['securitySchemes']={'Bearer':{'type':'http','scheme':'bearer'}}
        doc.update(security=[{'Bearer':[]}],servers=[{'url':'..'}])
        props=dict(url=dict(type='string',format='uri'),key=dict(type='string',writeOnly=True))
        for path in ('models','assessments'):
            op=doc['paths']['/v1/'+path]['post']
            fields=props.copy()
            required=list(fields)
            if path=='assessments':
                fields.update(model=dict(type='string'),confirm=dict(type='boolean',enum=[True]),
                              maxRequests=dict(type='integer',minimum=1,maximum=500),profile=dict(type='string',enum=list(acceptance.PROFILES)),limits=dict(type='object'))
                required+=['model','confirm','maxRequests']
                op['parameters']=[{'name':'Idempotency-Key','in':'header','required':True,'schema':{'type':'string','pattern':'^[A-Za-z0-9_-]{12,96}$'}}]
            op['requestBody']={'required':True,'content':{'application/json':{'schema':dict(type='object',properties=fields,required=required)}}}
        return doc

    @app.get('/v1/channels')
    async def history():return await channels()

    @app.get('/v1/reports')
    async def recent(limit:int=20,offset:int=0):
        if not 1<=limit<=100 or offset<0:raise HTTPException(400,'分页参数无效')
        rows=[d for d in await reports() if eligible(d)]
        return dict(total=len(rows),items=[summary(d) for d in rows[offset:offset+limit]])

    @app.get('/v1/reports/{ident}')
    async def report(ident:str):
        for d in await reports():
            if d['id']==ident and eligible(d):return summary(d)
        raise HTTPException(404,'报告不存在')

    @app.post('/v1/models')
    async def models(req:Request):
        x=await body(req)
        validate_target(x)
        data=await catalogue(x)
        return dict(models=data['models'])

    def validate_target(x):
        if not isinstance(x.get('url'),str) or not x['url'].startswith('https://') or not isinstance(x.get('key'),str) or not x['key'].strip():
            raise HTTPException(400,'需提供 HTTPS 渠道及独立渠道密钥')
        if x['key'].strip().startswith('rl_'):raise HTTPException(400,'请勿使用平台令牌作为渠道密钥')

    @app.post('/v1/assessments',status_code=202)
    async def create(req:Request):
        x=await body(req)
        validate_target(x)
        nonce=req.headers.get('idempotency-key','')
        if not re.fullmatch('[A-Za-z0-9_-]{12,96}',nonce):raise HTTPException(400,'请提供唯一 Idempotency-Key')
        if set(x)-{'url','key','model','profile','limits','confirm','maxRequests'} or x.get('confirm') is not True or not isinstance(x.get('model'),str):
            raise HTTPException(400,'请明确授权单型号测评')
        if type(x.get('maxRequests'))!=int or not 1<=x['maxRequests']<=500:raise HTTPException(400,'请提供请求上限 1–500')
        if not isinstance(x.get('profile','auto'),str) or x.get('profile','auto') not in acceptance.PROFILES:raise HTTPException(400,'验收要求无效')
        try:limits.parse(x.get('limits',{}))
        except (ValueError,TypeError,ArithmeticError):raise HTTPException(400,'预算参数无效')
        signature=digest(json.dumps(x,sort_keys=True))
        owner=req.state.grant
        async with lock:
            old=db.execute('select signature,result from api_requests where owner=? and nonce=?',(owner,nonce)).fetchone()
            if old:
                if old[0]!=signature:raise HTTPException(409,'请勿将幂等键用于不同请求')
                return json.loads(old[1])
            if active:raise HTTPException(409,'已有任务运行中')
            cat=await catalogue(dict(url=x['url'],key=x['key']))
            match=next((m for m in cat['models'] if m['id']==x['model']),None)
            if not match:raise HTTPException(400,'目录未列出该型号')
            if match['limit']>x['maxRequests']:raise HTTPException(409,'测评请求上限超过授权')
            if not authorized(db,req):raise HTTPException(401,'令牌已失效')
            result=await start(dict(auto=True,mode='真实调用',ticket=cat['ticket'],key=x['key'],models=[x['model']],
                                    confirm=True,profile=x.get('profile','auto'),limits=x.get('limits',{})))
            with db:db.execute('insert into api_requests values(?,?,?,?)',(owner,nonce,signature,json.dumps(result)))
            return result

    @app.post('/v1/assessments/{group}/cancel')
    async def cancel(group:str,req:Request):
        if not any(json.loads(v)['group']==group for v, in db.execute('select result from api_requests where owner=?',(req.state.grant,))):
            raise HTTPException(404,'任务不存在')
        if group not in active:raise HTTPException(409,'任务已结束')
        active[group].set()
        return dict(stopping=True)
