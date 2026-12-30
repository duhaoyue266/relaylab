"""Catalogue and one-click assessment. Credentials scoped to one user-entered origin."""
import asyncio, hashlib, json, re, secrets, time
from urllib.parse import urlsplit
import httpx
from fastapi import Request, HTTPException
from . import enrollment,engine,community,native, transport, reference, bank, mixing, routing, pair

def target(value,confirmed=None):
    value=value.strip().rstrip('/')
    if value.startswith('http://') and confirmed!=value:raise ValueError('HTTP 需确认')
    if not re.fullmatch(r'https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-]+)*',value):
        raise ValueError('请使用 HTTPS 地址')
    parsed=urlsplit(value)
    if parsed.port==0:raise ValueError()
    return re.sub(r'/(?:v1beta|v1)(?:/models|/chat/completions|/messages|/responses)?$','',value)

def protocol(row,fallback):
    kinds=row.get('supported_endpoint_types') or row.get('supported_endpoints') or []
    if isinstance(kinds,str):kinds=[kinds]
    for kind in kinds:
        k=str(kind).lower()
        if 'responses' in k:return 'responses'
        if 'anthropic' in k or 'messages' in k:return 'messages'
        if 'gemini' in k or 'generatecontent' in k:return 'gemini'
        if 'chat' in k or 'openai' in k:return 'chat'
    if row.get('type')=='model' and 'display_name' in row:return 'messages'
    if row.get('supportedGenerationMethods'):return 'gemini'
    if row.get('object')=='model' and fallback=='messages' and row.get('owned_by'):return 'chat'
    if 'codex' in row.get('id','').lower() and fallback=='chat':return 'responses'
    return fallback

def catalogue(obj,default):
    gem='models' in obj and 'data' not in obj
    items=obj.get('models' if gem else 'data',[])
    models={}
    for item in items:
        row={'id':item} if isinstance(item,str) else item
        if not isinstance(row,dict):continue
        mid=row.get('id') or row.get('name')
        if not isinstance(mid,str):continue
        if gem:mid=mid.removeprefix('models/')
        if not re.fullmatch(r'[\w.-]+(?:/[\w.-]+)*',mid) or len(mid)>150 or '..' in mid or mid.startswith(('sk-','AIza')):continue
        if gem and row.get('supportedGenerationMethods') and 'generateContent' not in row['supportedGenerationMethods']:continue
        models[mid]=protocol(row,'gemini' if gem else default)
    return models

async def discover(url,key,confirmed=None):
    root=target(url,confirmed)
    host=urlsplit(root).hostname
    await asyncio.to_thread(transport.check_destination,root,[host],allow_http=root.startswith("http://"))
    if not key or not key.isascii() or any(ch.isspace() for ch in key):raise ValueError()
    google=host=='generativelanguage.googleapis.com' or '/v1beta' in url
    anthropic=host=='api.anthropic.com' or url.rstrip('/').endswith('/messages')
    default='messages' if anthropic else 'responses' if url.rstrip('/').endswith('/responses') else 'chat'
    kinds=['gemini'] if google else ['messages'] if anthropic else [default,'messages','gemini']
    async with httpx.AsyncClient(timeout=10,trust_env=False,follow_redirects=False) as client:
        for i,p in enumerate(kinds):
            path='/v1beta/models' if p=='gemini' else '/v1/models'
            if i and p=='messages' and status==404:continue
            async with client.stream('GET',root+path,headers=native.auth(p,key)) as res:
                status=res.status_code
                if status in (401,403,404,405):continue
                if status!=200:raise HTTPException(400,'目录请求失败，HTTP '+str(status))
                data=bytearray()
                async for piece in res.aiter_bytes():
                    data.extend(piece)
                    if len(data)>4000000:raise ValueError()
                obj=json.loads(data)
                if not isinstance(obj,dict):raise ValueError()
                found=catalogue(obj,p)
                if found:return root,found
    raise HTTPException(400,'未获得可用模型，请检查渠道地址、密钥和目录权限')

def references(db):
    runs=[json.loads(r[0]) for r in db.execute('select data from reference_runs order by rowid desc')]
    projects=[json.loads(r[0]) for r in db.execute('select data from route_projects order by rowid desc')]
    choices={}
    for b in projects:
        if (b.get('live') and b.get('frozen') and not b.get('warning') and b['expiry']>time.time()
            and b['bank']==bank.DIGEST and b['version']==mixing.ALGORITHM and b.get('profile',{}).get('eligible')):
            choices.setdefault((b['protocol'],b['a']),('dual',b))
    for k,b in enrollment.build(db).items():choices.setdefault(k,('dual',b))
    for b in runs:
        if b['action']=='capture' and b['live'] and reference.eligibility(b,runs)=='可筛查':
            choices.setdefault((b['protocol'],b['model']),('single',b))
    return choices

def register(app,db):
    tickets={}
    @app.get('/community')
    async def inventory():return community.BANK['refs']
    @app.post('/catalogue')
    async def fetch(req:Request):
        x=await req.json()
        key=x.get('key','').strip()
        try:
            async with asyncio.timeout(22):
                root,models=await discover(x['url'],key,x.get('httpConfirmed'))
        except HTTPException:raise
        except Exception:raise HTTPException(400,'无法读取模型目录，请检查公网地址、HTTP 授权、网络及密钥')
        refs=references(db)
        options={}
        for model,p in models.items():
            if key in model or model.startswith(('-', '.', '_')):continue
            kind,base=refs.get((p,model),('none',{}))
            if enrollment.vendor(root,p):kind,base='enroll',{'id':'direct'}
            if kind=='none' and community.match(p,model):
                kind,base='public',community.match(p,model)
            extra=6 if (p,model) in engine.secondary.DATA and kind!='enroll' else 0
            options[model]=dict(protocol=p,kind=kind,base=base.get('id'),tokens=base.get('maxTokens',1024),normal=engine.profile(model,p)['output'],limit=extra+{'enroll':78,'dual':78,'single':38,'none':18,'public':19}[kind])
        ticket=secrets.token_urlsafe(24)
        while len(tickets)>=32:tickets.pop(next(iter(tickets)))
        tickets[ticket]=(time.monotonic(),root,hashlib.sha256(key.encode()).digest(),options)
        return dict(ticket=ticket,models=[dict(id=k,limit=v['limit'],kind=v['kind'],tokens=v['tokens'],normal=v['normal']) for k,v in options.items()])
    def resolve(x):
        try:
            stamp,url,key,models=tickets.pop(x['ticket'])
            plan=models[x['models']]
            if time.monotonic()-stamp>=900 or key!=hashlib.sha256(x['key'].strip().encode()).digest():raise ValueError()
            kind,base=references(db).get((plan['protocol'],x['models']),('none',{}))
            if enrollment.vendor(url,plan['protocol']):kind,base='enroll',{'id':'direct'}
            if plan['kind']=='public':
                kind,base='public',community.match(plan['protocol'],x['models'])
            if plan['kind']!=kind or plan['base']!=base.get('id'):raise ValueError()
            return url,plan,base
        except Exception:raise HTTPException(400,'目录已更新或过期，请刷新模型列表')
    return resolve

async def inspect_batch(d,base,url,key,event,save,consume):
    kind=d['check']
    if kind=='none' or event.is_set():return
    live=d['mode']=='真实调用'
    if live:
        try:await asyncio.wait_for(event.wait(),3)
        except TimeoutError:pass
        if event.is_set():return
    if kind=='enroll':return await enrollment.enroll(d,url,key,event,save,consume)
    if kind=='public':
        await community.run(d,base,url,key,event,save,consume)
        if d['rows'][-1]['status'] in (401,403,429):d['probePaused']=True
        return
    dual=kind=='dual'
    seeds=base['seeds'] if dual else [r['seed'] for r in base['rows']]
    q=dict(id=d['id'],httpConfirmed=d.get('httpConfirmed',False),mode=d['mode'],profile='fingerprint',single='relay',models=d['models'],
           protocol=d['protocol'],limit=len(seeds),rows=[],seeds=seeds,bank=dual)
    if not live:q['mock_answers']=[0]*42+[1]*18 if d['mode']=='掺水模拟' else [0]*60
    d['phase']='模型验真与掺水检测'
    offset=len(d['rows'])
    def sync(_):
        d['rows'][offset:]=[dict(r,seq=offset+i+1,kind='验真') for i,r in enumerate(q['rows'])]
        save(d)
    await pair.execute(q,{'target':url,'relaykey':key},event,sync,consume)
    if q['state']=='安全暂停':d['probePaused']=True
    if dual:
        if base.get('parents'):
            expected_ids=set(base['parents'])
            if len(expected_ids)!=4:return
        if time.time()>=base['expiry'] or q['state']!='已完成':return
        stats=mixing.classify(base['profile'],routing.answers(q),base['threshold'])
        d['proof']=dict(stats,source=base['id'],parents=base.get('parents',[]),threshold=base['threshold'],candidate=base['b'],calibrated=bool(base.get('calibration')))
    else:
        if time.time()-base['ts']>=reference.TTL:return
        stats=reference.comparison(base,dict(base,rows=q['rows'],state=q['state']))
        p=stats.get('p')
        d['proof']=dict(stats,source=base['id'],call='abstain' if p is None else 'different' if p<.05 else 'consistent')

def demo_base():
    a=[bank.item(i)[2][0] for i in range(60)]
    b=[bank.item(i)[2][1] for i in range(60)]
    return dict(id='demo-only',b='demo-B',expiry=time.time()+300,seeds=list(range(60)),threshold=.15,profile=mixing.fit([a,a,b,b]))

