"""Versioned, sealed route experiments. Independent from the legacy 20-pair reports."""
import asyncio,json,time,re,secrets,random,hashlib
from datetime import datetime
from urllib.parse import urlsplit
from fastapi import Request,HTTPException
from . import bank,mixing as m,native,pair

ORDER=['A','B','AA','BB']
def now():return datetime.now().isoformat(timespec='seconds')
def safe(v):return isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9][\w.-]{0,95}',v) and not v.lower().startswith(('sk-','aiza'))
def require(test,message):
    if not test:raise HTTPException(400,message)

def answers(d):
    data=[None]*bank.SIZE
    for r in d['rows']:
        if r['valid']:data[r['pair']-1]=r.get('choice')
    return data

def report(project):
    """Frozen decisions stay opaque to the operator until one-time reveal."""
    doc={k:v for k,v in project.items() if k not in ('seeds','profile','batches')}
    doc['eligible']=project.get('profile',{}).get('eligible')
    doc['useful']=len(project.get('profile',{}).get('items',[]))
    doc['groups']=project.get('profile',{}).get('groups',{})
    doc['expired']=time.time()>project['expiry']
    doc['batches']=[]
    labelled=[]
    for b in project['batches']:
        row={k:v for k,v in b.items() if k not in ('rows','prediction','model','seeds','mock_answers','models','variant','salt')}
        row['progress']=len(b['rows'])
        if b.get('label'):
            row['prediction']=b['prediction']
            if b['label'] in m.LABELS:labelled.append(dict(label=b['label'],call=b['prediction']['call']))
        doc['batches'].append(row)
    doc['summary']=m.summary(labelled) if labelled else None
    return doc

def close_batch(project,b):
    kind=b['role']
    vals=answers(b)
    if b['state']!='已完成' or len(b['rows'])!=bank.SIZE:
        if kind!='blind':return
    if kind in ORDER:
        if any(v is None for v in vals):
            b['state']='采样不全'
            return
        ids={r.get('returned_hash') for r in b['rows']}
        if project['live'] and (None in ids or len(ids)!=1):
            b['state']='返回版本不稳定'
            return
        snap=next(iter(ids))
        refs=project['refs']
        if len(kind)==2 and refs[kind[0]]['snapshot']!=snap:
            b['state']='版本变化，需重建'
            return
        refs[kind]=dict(id=b['id'],snapshot=snap,answers=vals)
        if len(refs)==4:
            project['profile']=m.fit([refs[k]['answers'] for k in ('A','AA','B','BB')])
            if project['live'] and refs['A']['snapshot']==refs['B']['snapshot']:
                project['profile']['eligible']=False
                project['warning']='两个参考返回相同版本，停止判读'
            project['expiry']=min(project['expiry'],time.time()+72*3600)
    elif kind=='null':
        if project['live'] and {r.get('returned_hash') for r in b['rows']}!={project['refs']['A']['snapshot']}:
            b['state']='参考漂移'
            project['warning']='原厂版本漂移，需重建实验'
            return
        clean=[answers(x) for x in project['batches'] if x['role']=='null' and x['state']=='已完成']
        project['calibration']=m.calibrate(project['profile'],clean)
        project['nullCount']=len(clean)
    elif kind=='blind':
        prediction=m.classify(project['profile'],vals,project['threshold'])
        if b['state']!='已完成' or time.time()>=project['expiry']:
            prediction.update(call='abstain',reason='批次未完成或参考过期')
        b['prediction']=prediction
        b['salt']=secrets.token_hex(16)
        b['sealedAt']=now()
        b['seal']=m.digest([b['salt'],project['frozen'],b['id'],prediction,vals])

def register(app,db,active,consume):
    db.execute('create table if not exists route_projects(id text primary key,data text)')
    db.execute('create table if not exists route_sim(id text primary key,data text)')
    def save(d):
        with db:db.execute('insert or replace into route_projects values(?,?)',(d['id'],json.dumps(d,ensure_ascii=False)))
    def get(ident):
        row=db.execute('select data from route_projects where id=?',(ident,)).fetchone()
        if not row:raise HTTPException(404,'未知实验')
        return json.loads(row[0])
    def projects():
        return [json.loads(x[0]) for x in db.execute('select data from route_projects order by rowid desc')]
    for d in projects():
        if d['state']=='运行中':
            b=d['batches'][-1]
            b['state']=d['state']='服务中断'
            close_batch(d,b)
            save(d)

    @app.get('/routing')
    async def listing():
        simulations=[json.loads(x[0]) for x in db.execute('select data from route_sim order by rowid desc limit 10')]
        return dict(bank=bank.VERSION,digest=bank.DIGEST,groups=[dict(title=k,items=[x[0] for x in v]) for k,v in bank.GROUPS],
                    projects=[report(d) for d in projects()],simulations=simulations)

    @app.post('/routing/sim')
    async def sim(req:Request):
        x=await req.json()
        seed=x.get('seed')
        noise=x.get('noise')
        require(type(seed)==int and 0<=seed<2**32 and noise in (0,.04,.08,.15,.25),'检查噪声与种子')
        out=await asyncio.to_thread(m.simulation,seed,noise)
        out.update(date=now(),id=secrets.token_hex(8))
        with db:db.execute('insert into route_sim values(?,?)',(out['id'],json.dumps(out)))
        return out

    async def work(d,b,params,event):
        try:
            async with asyncio.timeout(6500):
                await pair.execute(b,params,event,lambda _:save(d),consume)
        except TimeoutError:b['state']='批次超时'
        except Exception:b['state']='采集错误'
        finally:
            b.pop('mock_answers',None)
            try:close_batch(d,b)
            except Exception:b['state']='判定错误'
            d['state']=b['state']
            save(d)
            active.pop(b['id'],None)

    @app.post('/routing')
    async def launch(req:Request):
        x=await req.json()
        action=x.get('action')
        if action=='create':
            a,b=x.get('a'),x.get('b')
            p=x.get('protocol')
            require(safe(a) and safe(b) and a!=b and p in native.ROOT and safe(x.get('region')),'需两个不同的精确模型 ID、协议及区域代号')
            d=dict(id=secrets.token_hex(8),protocol=p,a=a,b=b,region=x['region'],live=x.get('live') is True,
                   state='待采集',created=now(),expiry=time.time()+14*86400,bank=bank.DIGEST,version=m.ALGORITHM,
                   seeds=[secrets.randbits(48) for _ in range(bank.SIZE)],batches=[],refs={},nullCount=0)
            save(d)
            return dict(id=d['id'])
        d=get(x.get('id'))
        if action=='export':
            require(d['state']!='运行中','请等待任务结束')
            for b in d['batches']:
                if b['role']=='blind' and not b.get('label'):
                    for field in ('rows','prediction','salt','mock_answers'):b.pop(field,None)
            return d
        require(d['state']!='运行中','当前批次仍在运行')
        if action=='reveal':
            b=next((b for b in d['batches'] if b['id']==x.get('batch')),None)
            require(b and b.get('seal') and not b.get('label'),'没有可揭盲的批次')
            label=x.get('label')
            require(label in (*m.LABELS,'unverified'),'请填写独立真值，未知时选择仅查看')
            require(b['seal']==m.digest([b['salt'],d['frozen'],b['id'],b['prediction'],answers(b)]),'记录校验未通过')
            b.update(label=label,revealedAt=now())
            save(d)
            return dict(ok=True)
        require(time.time()<d['expiry'] and d['version']==m.ALGORITHM and d['bank']==bank.DIGEST and not d.get('warning'),'实验过期、版本变化或参考漂移，需新建')
        if action=='freeze':
            require(not d.get('frozen') and d.get('profile',{}).get('eligible'),'需要有效参考且尚未锁定')
            require(d['nullCount']==0 or d.get('calibration'),'已有校准记录但样本不足或未通过，请继续校准')
            d['threshold']=d['calibration']['threshold'] if d.get('calibration') else .15
            d['frozen']=m.digest([d['bank'],d['version'],d['refs'],d['seeds'],d['threshold'],d['id']])
            save(d)
            return dict(ok=True)
        require(action=='collect','未知操作')
        if active:raise HTTPException(409,'已有任务正在执行')
        role=x.get('role')
        if len(d['refs'])<4:require(role==ORDER[len(d['refs'])],'请按顺序采集两个参考及复采')
        elif d.get('frozen'):require(role=='blind','已锁定，只能追加盲测')
        else:require(role=='null' and d['profile']['eligible'],'需增加校准样本或先锁定规则')
        ref=role!='blind'
        model=d['b'] if role in ('B','BB') else d['a']
        target=native.ROOT[d['protocol']] if ref else str(x.get('target','')).rstrip('/')
        key=x.get('key','')
        if d['live']:
            require(isinstance(key,str) and key.strip() and x.get('confirmed') is True and re.fullmatch(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?',target),'请核对根地址、授权和限额凭据')
        b=dict(id=secrets.token_hex(8),role=role,created=now(),profile='fingerprint',protocol=d['protocol'],models=[model],bank=bank.VERSION,
               limit=bank.SIZE,single='official' if ref else 'relay',seeds=d['seeds'],state='运行中',rows=[],mode='真实调用' if d['live'] else '隔离模拟')
        if not d['live']:
            # Deterministic reference pair sharing a subset of responses. Truth is operator-supplied.
            rate=x.get('rate',30) if not ref else (100 if role in ('B','BB') else 0)
            require(rate in m.RATES,'不支持的模拟比例')
            rng=random.Random(b['id'])
            pick=m.mask(rng,rate,x.get('pattern'))
            b['mock_answers']=[(s+(i in pick and i%7!=0))%4 for i,s in enumerate(d['seeds'])]
        d['batches'].append(b)
        d['state']='运行中'
        save(d)
        event=active[b['id']]=asyncio.Event()
        asyncio.create_task(work(d,b,dict(target=target,**{'refkey' if ref else 'relaykey':key}),event))
        return dict(id=d['id'])

