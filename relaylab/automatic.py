"""Catalogue and one-click assessment. Credentials scoped to one user-entered origin."""
import asyncio, hashlib, json, re, secrets, time
from urllib.parse import urlsplit,quote
import httpx
from fastapi import Request, HTTPException
from . import expectations,acceptance,calibration,selection,enrollment,engine,community,native, transport, reference, bank, mixing, routing, pair

def target(value,confirmed=None):
    value=value.strip().rstrip('/')
    if value.startswith('http://') and confirmed!=value:raise ValueError('HTTP 需确认')
    if not re.fullmatch(r'https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9_-]+)*',value):
        raise ValueError('请使用 HTTPS 地址')
    parsed=urlsplit(value)
    if parsed.port==0:raise ValueError()
    return re.sub(r'/(?:v1beta|v1)(?:/models|/chat/completions|/messages|/responses)?$','',value)

def protocol(row,fallback):
    kinds=selection.declared(row)
    if kinds:return kinds[0]
    if row.get('type')=='model' and 'display_name' in row:return 'messages'
    if row.get('supportedGenerationMethods'):return 'gemini'
    if row.get('object')=='model' and fallback=='messages' and row.get('owned_by'):return 'chat'
    if 'codex' in row.get('id','').lower() and fallback=='chat':return 'responses'
    return fallback

def catalogue(obj,default,hints=None):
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
        if hints is not None:
            hints[mid]=selection.declared(row)
            hints[('claims',mid)]=acceptance.declarations(row)
        models[mid]=protocol(row,'gemini' if gem else default)
    return models

async def discover(url,key,confirmed=None,hints=None):
    root=target(url,confirmed)
    host=urlsplit(root).hostname
    await asyncio.to_thread(transport.check_destination,root,[host],allow_http=root.startswith("http://"))
    if not key or not key.isascii() or any(ch.isspace() for ch in key):raise ValueError()
    google=host=='generativelanguage.googleapis.com' or '/v1beta' in url
    anthropic=host=='api.anthropic.com' or url.rstrip('/').endswith('/messages')
    default='messages' if anthropic else 'responses' if url.rstrip('/').endswith('/responses') else 'chat'
    kinds=[default,'messages','gemini']
    if google:kinds=['gemini','chat','messages']
    if anthropic:kinds=['messages','chat','gemini']
    if host in {urlsplit(v).hostname for v in native.ROOT.values()}:kinds=kinds[:1]
    previous=None
    errors=[]
    async with httpx.AsyncClient(timeout=10,trust_env=False,follow_redirects=False) as client:
        for i,p in enumerate(kinds):
            path='/v1beta/models' if p=='gemini' else '/v1/models'
            if previous==path and errors and errors[-1] in (404,405,500,502,503):continue
            previous=path
            async with client.stream('GET',root+path,headers=native.auth(p,key)) as res:
                status=res.status_code
                if status in (401,403,404,405,500,502,503):
                    errors.append(status)
                    continue
                if status!=200:raise HTTPException(400,'目录请求失败，HTTP '+str(status))
                data=bytearray()
                async for piece in res.aiter_bytes():
                    data.extend(piece)
                    if len(data)>4000000:raise ValueError()
                try:obj=json.loads(data)
                except ValueError:continue
                if not isinstance(obj,dict):continue
                found=catalogue(obj,p,hints)
                if found:
                    if root==calibration.GOOGLE:
                        cursor=obj.get('nextPageToken')
                        seen=set()
                        while cursor:
                            if not isinstance(cursor,str) or len(cursor)>4096 or cursor in seen or len(seen)>=12:
                                raise HTTPException(400,'Google 目录分页异常，请稍后重试')
                            seen.add(cursor)
                            async with client.stream('GET',root+path+'?pageToken='+quote(cursor,safe=''),headers=native.auth(p,key)) as page:
                                page.raise_for_status()
                                raw=bytearray()
                                async for chunk in page.aiter_bytes():
                                    raw.extend(chunk)
                                    if len(raw)>4000000:raise ValueError()
                                obj=json.loads(raw)
                            found.update(catalogue(obj,p,hints))
                            cursor=obj.get('nextPageToken')
                    return root,found
    codes='、'.join(map(str,dict.fromkeys(errors)))
    hint='请检查密钥与目录权限' if 401 in errors or 403 in errors else '请核对地址、版本前缀和渠道目录服务'
    raise HTTPException(400,'未取得模型列表'+('（HTTP '+codes+'）' if codes else '')+'，'+hint)

def references(db):
    runs=[json.loads(r[0]) for r in db.execute('select data from reference_runs order by rowid desc')]
    projects=[json.loads(r[0]) for r in db.execute('select data from route_projects order by rowid desc')]
    choices={}
    for b in projects:
        if (b.get('live') and b.get('frozen') and not b.get('warning') and b['expiry']>time.time()
            and b['bank']==bank.DIGEST and b['version']==mixing.ALGORITHM and b.get('profile',{}).get('eligible')):
            choices.setdefault((b['protocol'],b['a']),('dual',b))
    groups=enrollment.collect(db)
    for k,b in enrollment.build(db,groups).items():
        if b.get('calibration') and not choices.get(k,('',{}))[1].get('calibration'):choices[k]=('dual',b)
        else:choices.setdefault(k,('repeat' if 'stable' in b else 'dual',b))
    for b in runs:
        if b['action']=='capture' and b['live'] and reference.eligibility(b,runs)=='可筛查':
            choices.setdefault((b['protocol'],b['model']),('single',b))
    for k,rows in groups.items():
        if k[0]!='gemini' or k in choices or len(enrollment.contiguous(rows))!=1:continue
        row=rows[0]
        choices[k]=('initial',dict(id='initial-'+row['id'],parents=[row['id']],seeds=enrollment.seeds(k[0]),
                      stable=[i for i,x in enumerate(row['answers']) if x],answers=row['answers'],expiry=row['ts']+72*3600))
    return choices

def register(app,db):
    tickets={}
    @app.get('/community')
    async def inventory():return community.BANK['refs']
    @app.get('/standards')
    async def inventory_standards():
        groups=enrollment.collect(db)
        indexed=enrollment.build(db,groups)
        direct=sum(map(len,groups.values()))
        return dict(library=calibration.inventory(groups,indexed),direct=direct,pairs=sum('profile' in b for b in indexed.values()),repeats=sum('stable' in b for b in indexed.values()),
            numeric=[dict(model=v['model'],samples=v['iterations'],date=v['timestamp'][:10]) for v in engine.standards.AIG.values()],
            tokens=[dict(model=k[1],protocol=k[0],**v) for k,v in engine.standards.TOKEN_BANK.items()])
    @app.post('/catalogue')
    async def fetch(req:Request):
        return await get_catalogue(await req.json())
    async def get_catalogue(x):
        key=x.get('key','').strip()
        try:
            async with asyncio.timeout(22):
                hints={}
                root,models=await discover(x['url'],key,x.get('httpConfirmed'),hints)
        except HTTPException:raise
        except httpx.TimeoutException:
            raise HTTPException(504,'服务器连接原厂超时，请检查 Google API 出站网络' if x.get('url')==calibration.GOOGLE else '目录请求超时')
        except Exception:raise HTTPException(400,'无法读取模型目录，请检查公网地址、HTTP 授权、网络及密钥')
        refs=references(db)
        options={}
        for model,p in models.items():
            if key in model or model.startswith(('-', '.', '_')):continue
            options[model]=selection.bundle(root,model,p,hints.get(model,[]),refs)
            options[model]['claims']=hints.get(('claims',model),{})
        ticket=secrets.token_urlsafe(24)
        while len(tickets)>=32:tickets.pop(next(iter(tickets)))
        tickets[ticket]=(time.monotonic(),root,hashlib.sha256(key.encode()).digest(),options)
        return dict(sources=expectations.OPTIONS,google=root==calibration.GOOGLE,ticket=ticket,models=[dict(id=k,family=expectations.family(k),sources=expectations.options(k),limit=v['limit'],kind=v['kind'],tokens=v['tokens'],normal=v['normal'],alternatives=len(v['plans'])-1) for k,v in options.items()])
    def resolve(x):
        try:
            stamp,url,key,models=tickets.pop(x['ticket'])
            requested=x['models']
            names=requested if isinstance(requested,list) else [requested]
            if not 1<=len(names)<=4 or len(set(names))!=len(names):raise ValueError()
            if time.monotonic()-stamp>=900 or key!=hashlib.sha256(x['key'].strip().encode()).digest():raise ValueError()
            refs=references(db)
            missing=x.get('requiredModel','')
            if missing and (not isinstance(missing,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._/-]{0,95}',missing) or missing.lower().startswith(('sk-','aiza')) or x['key'].strip() in missing or '..' in missing):raise ValueError()
            if missing and missing not in names and missing in models:raise ValueError()
            selected=[]
            for model in names:
                opt=models[model]
                if missing and missing not in models:opt['missing']=missing
                checked=[]
                for expected in opt['plans']:
                    plan,base=selection.plan(url,model,expected['protocol'],refs)
                    if expected!=plan:raise ValueError()
                    checked.append((plan,base))
                selected.append((model,opt,checked))
            if x.get('_queue'):return url,selected
            return url,*selected[0][2][0]
        except Exception:raise HTTPException(400,'目录已更新或过期，请刷新模型列表')
    resolve.catalogue=get_catalogue
    return resolve

async def inspect_batch(d,base,url,key,event,save,consume):
    kind=d['check']
    if kind=='numeric':
        d['proof']=engine.standards.compare_numbers(d)
        return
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
    dual=kind in ('dual','repeat','initial')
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
    if kind in ('repeat','initial'):
        if time.time()>=base['expiry'] or q['state']!='已完成':return
        answers=routing.answers(q)
        usable=[i for i in base['stable'] if answers[i]]
        same=sum(answers[i]==base['answers'][i] for i in usable)
        d['proof']=dict(source=base['id'],parents=base['parents'],call='abstain',valid=len(usable),same=same,
                        verdict=('单轮参考' if kind=='initial' else '稳定题')+f'相符 {same}/{len(usable)}，未校准')
        return
    if dual:
        if base.get('parents'):
            expected_ids=set(base['parents'])
            if len(expected_ids)!=4:return
        if time.time()>=base['expiry'] or q['state']!='已完成':return
        stats=mixing.classify(base['profile'],routing.answers(q),base['threshold'])
        d['proof']=dict(stats,source=base['id'],parents=base.get('parents',[]),threshold=base['threshold'],candidate=base['b'],calibrated=bool(base.get('calibration')),
                        calibration=base.get('calibration'),held=base.get('held'),holdIds=base.get('holdIds',[]))
    else:
        if time.time()-base['ts']>=reference.TTL:return
        stats=reference.comparison(base,dict(base,rows=q['rows'],state=q['state']))
        p=stats.get('p')
        d['proof']=dict(stats,source=base['id'],call='abstain' if p is None else 'different' if p<.05 else 'consistent')

def demo_base():
    a=[bank.item(i)[2][0] for i in range(60)]
    b=[bank.item(i)[2][1] for i in range(60)]
    return dict(id='demo-only',b='demo-B',expiry=time.time()+300,seeds=list(range(60)),threshold=.15,profile=mixing.fit([a,a,b,b]))

