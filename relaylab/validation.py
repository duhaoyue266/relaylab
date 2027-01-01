"""Independent validation. Never train on external vendor scores or on blind labels."""
import collections,json,math,random,statistics,time
from fastapi import Request,HTTPException
from . import bank,mixing,enrollment,transfer,routing,stats

TRUTH=('same','different','mixed')
CALLS=('consistent','different','mixed','abstain')
def fraction(k,n):
    return dict(k=k,n=n,rate=round(k/n,4) if n else None,interval=stats.wilson_interval(k,n))

def metrics(rows):
    cells={k:dict.fromkeys(CALLS,0) for k in TRUTH}
    for r in rows:
        if r['label'] in TRUTH:cells[r['label']][r['call']]+=1
    a,b,c=cells.values()
    valid=lambda d:sum(d.values())-d['abstain']
    n=sum(sum(d.values()) for d in cells.values())
    judged=sum(valid(d) for d in cells.values())
    fp=fraction(a['different']+a['mixed'],valid(a))
    missed=b['consistent']+c['consistent']
    fn=fraction(missed,valid(b)+valid(c))
    return dict(matrix=cells,n=n,excluded=len(rows)-n,fp=fp,fn=fn,
        replacementMiss=fraction(b['consistent'],valid(b)),mixMiss=fraction(c['consistent'],valid(c)),
        undetected=fraction(missed+b['abstain']+c['abstain'],sum(b.values())+sum(c.values())),
        accuracy=fraction(a['consistent']+b['different']+c['mixed'],judged),
        abstain=fraction(n-judged,n),coverage=fraction(judged,n))

def live_blinds(db):
    results=[]
    for raw, in db.execute('select data from route_projects'):
        d=json.loads(raw)
        if not d.get('live') or not d.get('frozen'):continue
        rows=[]
        invalid=pending=0
        for b in d['batches']:
            if b['role']!='blind':continue
            if not b.get('label'):pending+=1;continue
            seal=mixing.digest([b['salt'],d['frozen'],b['id'],b['prediction'],routing.answers(b)])
            if seal!=b.get('seal'):invalid+=1;continue
            rows.append(dict(label=b['label'],call=b['prediction']['call']))
        results.append(dict(project=d['id'],model=d['a'],other=d['b'],protocol=d['protocol'],
            calibrated=bool(d.get('calibration')),pending=pending,invalid=invalid,metrics=metrics(rows)))
    return results

def archive(db):
    rows=collections.Counter()
    for raw, in db.execute("select data from reports where json_extract(data,'$.check')='enroll'"):
        d=json.loads(raw)
        if d.get('mode')!='真实调用' or d.get('state')!='已完成' or not d.get('enrolled'):continue
        source='迁入' if d.get('transferred') else '直采'
        role='盲测' if d.get('reservedBlind') else '参考'
        rows[(source,role,d['protocol'],d['models'][0],d['date'][:10])]+=1
    return [dict(source=k[0],role=k[1],protocol=k[2],model=k[3],date=k[4],count=n) for k,n in sorted(rows.items(),key=lambda x:x[0][-1],reverse=True)]

def inventory(db):
    groups=enrollment.collect(db)
    result=[]
    full=enrollment.collect(db,True)
    index=enrollment.build(db,groups)
    for (p,m),allrows in groups.items():
        runs=enrollment.contiguous(allrows)
        ref=index.get((p,m),{})
        result.append(dict(model=m,protocol=p,rounds=len(runs),reserved=sum(r['reserved'] for r in full[p,m]),imported=sum(r['imported'] for r in full[p,m]),needed=max(0,2-len(runs)),
            peer=ref.get('b'),calibrated=bool(ref.get('calibration')),hold=ref.get('held',0),
            useful=len(ref.get('profile',{}).get('items',ref.get('stable',[]))),
            validUntil=ref.get('expiry',runs[-1]['ts']+72*3600)))
    return result

def replay(groups,p,a,b):
    if a==b or not all((p,k) in groups for k in (a,b)):raise ValueError('需要相同协议的不同型号')
    aa,bb=(list(reversed(enrollment.contiguous(groups[p,k]))) for k in (a,b))
    if min(len(aa),len(bb))<3 or aa[0]['version']==bb[0]['version']:raise ValueError('每个不同版本需要至少三轮')
    ta=[r for r in aa if not r.get('reserved')][:2]
    tb=[r for r in bb if not r.get('reserved')][:2]
    if len(ta)!=2 or len(tb)!=2:raise ValueError('训练批次不足')
    train=ta+tb
    profile=mixing.fit([r['answers'] for r in train])
    if not profile['eligible']:raise ValueError('稳定差异题不足')
    cutoff=max(r['ts'] for r in train)
    aa=[r for r in aa if r['ts']>cutoff]
    bb=[r for r in bb if r['ts']>cutoff]
    cal=None
    tuning=[]
    candidates=[r for r in aa if not r.get('reserved')]
    if len(candidates)>=19 and len(aa)>19 and bb:
        candidate=candidates[:19]
        limit=candidate[-1]['ts']
        if any(r['ts']>limit and r.get('reserved') for r in bb) and any(r['ts']>limit and r.get('reserved') for r in aa):
            tuning=candidate
            cal=mixing.calibrate(profile,[r['answers'] for r in tuning])
            if not cal:raise ValueError('独立阈值校准未通过')
            aa=[r for r in aa if r['ts']>limit]
            bb=[r for r in bb if r['ts']>limit]
    aa=[r for r in aa if r.get('reserved')]
    bb=[r for r in bb if r.get('reserved')]
    if not aa or not bb:raise ValueError('需在两个型号均完成双采后，各追加一轮未参与训练的样本')
    aa,bb=aa[:min(len(aa),len(bb))],bb[:min(len(aa),len(bb))]
    ids=[r['id'] for r in train+tuning+aa+bb]
    if len(set(ids))!=len(ids):raise ValueError('批次重复')
    seed=mixing.digest([bank.DIGEST,mixing.ALGORITHM,ids,p,a,b])
    rng=random.Random(seed)
    limit=cal['threshold'] if cal else .15
    cases=[]
    for left,right in zip(aa,bb):
        for rate in mixing.RATES:
            for pattern in (['pure'] if rate in (0,100) else ['random','block','switch','session']):
                mask=mixing.mask(rng,rate,pattern)
                values=[(right if i in mask else left)['answers'][i] for i in range(bank.SIZE)]
                cases.append((rate,pattern,values))
    rng.shuffle(cases)
    predictions=[mixing.classify(profile,values,limit)['call'] for _,_,values in cases]
    rows=[dict(label='same' if rate==0 else 'different' if rate==100 else 'mixed',call=pred,rate=rate,pattern=pattern)
          for (rate,pattern,_),pred in zip(cases,predictions)]
    return dict(id=seed[:16],model=a,other=b,protocol=p,threshold=limit,calibrated=bool(cal),
        parents=ids,training=4,calibration=len(tuning),pairs=min(len(aa),len(bb)),metrics=metrics(rows),
        byRate=[dict(rate=k,metrics=metrics([r for r in rows if r['rate']==k])) for k in mixing.RATES],
        byPattern=[dict(pattern=k,metrics=metrics([r for r in rows if r['pattern']==k])) for k in ('random','block','switch','session')])

def cross(rows):
    pairs=[x for x in rows if x.get('external')!=None and x.get('points')!=None]
    differences=[x['points']-x['external'] for x in pairs]
    both=[x for x in pairs if x['decision'] in ('合格','不合格')]
    topics=[]
    for k in FAILURES:
        matched=[r for r in pairs if k in r['failed']]
        if matched:topics.append(dict(topic=k,external=len(matched),both=sum(k in r.get('local',[]) for r in matched),
                                       unknown=sum(k not in r.get('checked',[]) for r in matched)))
    return dict(topics=topics,n=len(pairs),agreement=fraction(sum((x['decision']=='合格')==(x['external']>=80) for x in both),len(both)),
        pending=len(pairs)-len(both),bias=round(statistics.mean(differences),2) if pairs else None,
        mae=round(statistics.mean(map(abs,differences)),2) if pairs else None,
        pairs=[{k:x[k] for k in ('id','model','date','points','external','decision','deltaMinutes','failed')} for x in pairs])

# Preserve the ceiling and evidence gaps. Candidate policies only move points
# between included dimensions and never change production reports.
POLICIES={'current':{},'identity':{'验真与掺水':1.3,'业务交付':.8},
          'delivery':{'业务交付':1.35,'流式稳定性':1.4},'ability':{'固定能力题':1.5,'动态推理':1.5,'材料核验':1.5},
          'meter':{'Token 计量':1.5,'扣费核对':1.5}}
def shadow(row,key):
    if key=='current':return row['points']
    weights=POLICIES[key]
    parts=row['parts']
    mul=lambda p:weights.get(p['name'],1)
    total=sum(p['max']*mul(p) for p in parts)
    if not total:return None
    score=math.floor(.5+sum(p['value']*mul(p) for p in parts)*sum(p['max'] for p in parts)/total)
    return min(79 if row['capped'] else 100,score)

def evaluate(rows,key):
    good=[r for r in rows if r['truth']=='pass']
    bad=[r for r in rows if r['truth']=='fail']
    fa=sum(shadow(r,key)>=80 and r['eligible'] for r in bad)
    fr=sum(shadow(r,key)<80 or not r['eligible'] for r in good)
    return dict(n=len(rows),falseAccept=fraction(fa,len(bad)),falseReject=fraction(fr,len(good)),
                balanced=round(1-(fa/len(bad)+fr/len(good))/2,4) if good and bad else None)

def calibrate(rows):
    cohorts=collections.defaultdict(list)
    for r in rows:
        if r.get('truth') in ('pass','fail') and r.get('parts') and r['decision'] in ('合格','不合格'):
            cohorts[r['cohort']].append(r)
    out=[]
    for key,group in cohorts.items():
        train,test=[],[]
        for r in group:
            (test if int(mixing.digest(r['channel'])[:8],16)%4==0 else train).append(r)
        candidates={k:evaluate(train,k) for k in POLICIES}
        sufficient=all(min(x['falseAccept']['n'],x['falseReject']['n'])>=10 for x in (candidates['current'],evaluate(test,'current')))
        winner=max(candidates,key=lambda k:candidates[k]['balanced'] or 0) if sufficient else None
        current=evaluate(test,'current')
        challenger=evaluate(test,winner) if winner else None
        out.append(dict(cohort=key,train=len(train),test=len(test),candidate=winner,current=current,challenger=challenger,
            improved=bool(winner and challenger['balanced']>current['balanced'] and challenger['falseAccept']['rate']<=current['falseAccept']['rate'])))
    return out

FAILURES=('指纹','参数','缓存','流式','工具','结构化','计量','连通性','推理','上下文','多模态')
def record(d,x):
    if not d.get('check') or d.get('captureOnly') or d.get('origin') or d['mode']!='真实调用' or not d.get('channel'):raise ValueError()
    g=d['grade']
    if d['state']!='已完成' or g.get('points') is None:raise ValueError()
    external=x.get('external')
    truth=x.get('truth','unknown')
    if truth not in ('pass','fail','unknown'):raise ValueError()
    if truth!='unknown' and x.get('source') not in ('contract','audit'):raise ValueError()
    if truth!='unknown' and x.get('independent') is not True:raise ValueError()
    if external is None and truth=='unknown':raise ValueError()
    failed=x.get('failed',[])
    if not isinstance(failed,list) or not all(k in FAILURES for k in failed):raise ValueError()
    if external!=None:
        if type(external)!=int or not 0<=external<=100 or x.get('matched') is not True:raise ValueError()
        if type(x.get('at'))!=int or abs(x['at']-d['epoch'])>3600:raise ValueError()
    checked,local=[],[]
    parts={'指纹':'验真与掺水','参数':'参数约束','缓存':'前缀缓存','流式':'流式稳定性','计量':'Token 计量','推理':'推理能力','上下文':'上下文召回','多模态':'多模态'}
    for key,name in parts.items():
        part=next((p for p in g.get('parts',[]) if p['name']==name and p.get('included')),None)
        if part:
            checked.append(key)
            if part['value']<part['max']:local.append(key)
    for key,task in [('工具','tool_roundtrip'),('结构化','json_schema'),('连通性','short_text')]:
        obs=[r for r in d['rows'] if r.get('task')==task and r.get('kind')=='生成']
        if obs:
            checked.append(key)
            if any(r['result']!='通过' for r in obs) or (key=='工具' and len(obs)<2):local.append(key)
    return dict(checked=checked,local=local,id=d['id'],channel=d['channel'],model=d['models'][0],date=d['date'],points=g['points'],
        external=external,truth=truth,source=x.get('source') if truth!='unknown' else None,decision=g['label'],
        deltaMinutes=round((x['at']-d['epoch'])/60,1) if external!=None else None,failed=failed,
        capped=bool(g.get('caps')),eligible=g['label']=='合格' or (not g.get('caps') and g.get('evidence',{}).get('call')=='consistent' and bool((d.get('proof') or {}).get('calibrated'))),
        parts=[{k:p[k] for k in ('name','max','value')} for p in g.get('parts',[]) if p.get('included')],
        cohort=' / '.join([g['version'],d['protocol'],d.get('acceptance',{}).get('profile','auto'),d['models'][0],d['check'],str(d.get('perf',{}).get('ladder',False)),str(d.get('perf',{}).get('hours',0))]))

def register(app,db,active,reports):
    db.executescript('create table if not exists external_reviews(id text primary key,data text);create table if not exists replay_runs(id text primary key,data text);')
    def read(table):return [json.loads(x[0]) for x in db.execute('select data from '+table+' order by rowid desc')]
    @app.get('/validation')
    async def status():
        reviews=read('external_reviews')
        return dict(method='validation-9',generated=int(time.time()),bank=bank.DIGEST,archive=archive(db),direct=inventory(db),blind=live_blinds(db),replays=read('replay_runs')[:10],
                    cross=cross(reviews),weights=calibrate(reviews),policies=POLICIES,failures=FAILURES,reviewed=[r['id'] for r in reviews])
    @app.post('/validation')
    async def manage(req:Request):
        if len(await req.body())>4000000:raise HTTPException(413,'文件过大')
        try:
            x=await req.json()
            action=x.get('action')
            if action=='discard':
                if not isinstance(x.get('id'),str):raise ValueError()
                with db:db.execute('delete from external_reviews where id=?',(x['id'],))
                return dict(ok=True)
            if action=='review':
                d=next(d for d in await reports() if d['id']==x.get('id'))
                row=record(d,x)
                with db:db.execute('insert or replace into external_reviews values(?,?)',(d['id'],json.dumps(row)))
                return dict(saved=True)
            if action=='replay':
                data=replay(enrollment.collect(db,True),x['protocol'],x['a'],x['b'])
                with db:db.execute('insert or ignore into replay_runs values(?,?)',(data['id'],json.dumps(data)))
                return data
            if action=='export':return transfer.pack(db)
            if action=='import' and x.get('trusted') is True:
                if active:raise HTTPException(409,'请等待当前测评结束')
                payload=x['payload']
                if not 1<=len(payload['records'])<=100:raise ValueError()
                known={r['id']:r for rows in enrollment.collect(db,True).values() for r in rows}
                seen={(r['p'],r['model'],r['ts']) for r in known.values()}
                used=set()
                for row in payload['records']:
                    if row['id'] in used:raise ValueError()
                    used.add(row['id'])
                    key=(row['p'],row['model'],row['ts'])
                    if row['id'] not in known and key in seen:raise ValueError()
                    seen.add(key)
                    if type(row['ts']) not in (int,float) or not math.isfinite(row['ts']):raise ValueError()
                    if not isinstance(row['answers'],list) or type(row.get('reserved',False))!=bool:raise ValueError()
                    if row.get('meter')!=None and not isinstance(row['meter'],list):raise ValueError()
                return dict(inserted=transfer.install(db,payload))
            raise ValueError()
        except (StopIteration,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError,OverflowError):
            raise HTTPException(400,'请检查报告、时间、题库版本及参考样本。回放需要双采后两个不同版本各有独立留出批次。')
