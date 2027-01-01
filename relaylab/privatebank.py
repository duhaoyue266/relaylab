"""Administrator-owned declarative suites. Do not serialize prompts into reports."""
import hashlib,json,re,statistics,time
from fastapi import HTTPException,Request
from . import native,acceptance

def validate(payload):
    if not isinstance(payload,dict) or set(payload)!={'name','cases'}:raise ValueError()
    name=payload['name']
    if not isinstance(name,str) or not re.fullmatch(r'[\w .-]{1,40}',name) or not name.strip():raise ValueError()
    cases=payload['cases']
    if not isinstance(cases,list) or not 1<=len(cases)<=20:raise ValueError()
    for c in cases:
        if not isinstance(c,dict) or set(c)!={'prompt','rule','expected'}:raise ValueError()
        for key in ('prompt','expected'):
            if not isinstance(c[key],str) or not 1<=len(c[key].strip())<=4000 or len(c[key])>4000:raise ValueError()
        if c['rule'] not in ('exact','contains','json'):raise ValueError()
        if c['rule']=='json':
            data=acceptance.strict_json(c['expected'])
            json.dumps(data,allow_nan=False)
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    if len(raw.encode())>65536 or re.search(r'(?i)(sk-[\w-]{12,}|AIza[\w-]{20,}|Bearer\s+\S{8,})',raw):raise ValueError()
    return hashlib.sha256(raw.encode()).hexdigest(),raw

def match(c,text):
    value=text.strip()
    target=c['expected'].strip()
    if c['rule']=='exact':return value==target
    if c['rule']=='contains':return target in value
    try:return acceptance.same(acceptance.strict_json(value),acceptance.strict_json(target))
    except (ValueError,RecursionError):return False

def load(db,ident):
    if not isinstance(ident,str):raise HTTPException(400,'题库编号无效')
    row=db.execute('select data from private_banks where id=?',(ident,)).fetchone()
    if not row:raise HTTPException(409,'题库已删除，请重新选择')
    return json.loads(row[0])

def attach(db,x,jobs,routes):
    ident=x.get('bank')
    if not ident:return
    if x.get('sendQuestions') is not True or any(not u.startswith('https://') for u,k in routes.values()):
        raise HTTPException(400,'私有题目仅发送至已确认的 HTTPS 渠道')
    suite=load(db,ident)
    for d,paths in jobs:
        d['business']=dict(id=ident,name=suite['name'],count=len(suite['cases']))
        d['budget']+=len(suite['cases'])
        for target,_ in paths:
            target['plan']+=[dict(task_type='business',index=i,title=f'业务题 {i+1}',steps=1) for i in range(len(suite['cases']))]

def request(d,c):
    p=d['protocol']
    path,body=native.request(p,d['models'][0],[dict(role='user',content=c['prompt'])])
    if p=='chat' and d['rules']['family']!='GPT':body['max_tokens']=body.pop('max_completion_tokens')
    return dict(path=path,body=body)

def check(d,r,c,out):
    if r.get('stream') or out.get('terminal_state')!=native.END[d['protocol']] or out.get('error'):return '协议未完成'
    if not isinstance(out.get('content'),str) or not out['content'].strip():return '空响应'
    r['assessed']=True
    return '通过' if match(c,out['content']) else '内容不符'

def summary(d):
    b=d['business']
    rows=[r for r in d['rows'] if r.get('task')=='business']
    valid=sum(bool(r.get('assessed')) for r in rows)
    passed=sum(r['result']=='通过' for r in rows)
    return dict(valid=valid,passed=passed,score=round(100*passed/valid,1) if valid==b['count'] else None,
                items=[dict(seq=r['seq'],case=r['case'],result=r['result']) for r in rows])

def board(reports,now=None):
    now=now or time.time()
    groups={}
    for d in reports:
        if not d.get('perf') or d.get('captureOnly') or d.get('mode')!='真实调用' or not 0<=now-d['epoch']<=30*86400:continue
        cfg=d['perf']
        key=(d['models'][0],d['protocol'],d['acceptance']['profile'],cfg['ladder'],cfg['hours'],d.get('business',{}).get('id'),d.get('validationVersion',0))
        groups.setdefault(key,{}).setdefault(d['channel'],[]).append(d)
    result=[]
    for key,channels in groups.items():
        items=[]
        for channel,docs in channels.items():
            docs.sort(key=lambda d:d['epoch'],reverse=True)
            complete=[d for d in docs if d['state']=='已完成' and d['grade'].get('points')!=None]
            def med(xs):return round(statistics.median(xs),2) if xs else None
            def speed(k):return med([d['performance']['base'][k] for d in complete if d['performance']['base'][k]!=None])
            n=len(complete)
            passed=sum(d['grade']['label']=='合格' for d in complete)
            private=[d['businessResult']['score'] for d in complete if d.get('businessResult',{}).get('score')!=None]
            items.append(dict(channel=channel,label=docs[0]['perf']['label'].split(' · ',1)[-1],latest=docs[0]['id'],
                attempts=len(docs),complete=n,passed=passed,score=med([d['grade']['points'] for d in complete]),
                coverage=med([d['grade']['coverage'] for d in complete]),business=med(private),ttft=speed('ttft'),tps=speed('tps'),
                rank=None,rate=round(100*passed/len(docs),1)))
        items.sort(key=lambda x:(x['complete']<3,-x['rate'],-(x['score'] or 0),x['channel']))
        for i,item in enumerate(items,1):
            if item['complete']>=3:
                prev=items[i-2] if i>1 else None
                item['rank']=prev['rank'] if prev and (prev['rate'],prev['score'])==(item['rate'],item['score']) else i
        result.append(dict(model=key[0],protocol=key[1],profile=key[2],ladder=key[3],hours=key[4],bank=key[5],policy='校准版' if key[6] else '旧版',items=items))
    return result

def register(app,db,active,reports):
    db.execute('CREATE TABLE IF NOT EXISTS private_banks(id TEXT PRIMARY KEY,data TEXT NOT NULL)')
    @app.get('/banks')
    async def listing():
        return [dict(id=k,name=s['name'],count=len(s['cases'])) for k,raw in db.execute('select id,data from private_banks order by rowid desc') for s in [json.loads(raw)]]
    @app.post('/banks')
    async def change(req:Request):
        if len(await req.body())>100000:raise HTTPException(413,'题库过大')
        try:
            x=await req.json()
            if x.get('action')=='delete':
                if active:raise HTTPException(409,'任务运行中，请稍后删除')
                load(db,x['id'])
                with db:db.execute('delete from private_banks where id=?',(x['id'],))
                return dict(deleted=True)
            ident,raw=validate(x)
            with db:db.execute('insert or ignore into private_banks values(?,?)',(ident,raw))
            return dict(id=ident)
        except (ValueError,TypeError,AttributeError,KeyError,RecursionError):raise HTTPException(400,'请检查题库格式、大小、重复字段及敏感凭据')
    @app.get('/board')
    async def ranking():return board(await reports())
