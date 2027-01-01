"""Bounded service measurements. Rate limits stop the staircase, never raise its load."""
import asyncio,hashlib,secrets,time,statistics,copy,json
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlsplit
import httpx
from . import delivery,ledger,limits,native,acceptance,diagnosis,transport,special,stats

LEVELS=(1,2,4)
VERSION='service-7'
SPEED=('run1','run2','run3')
def options(x):
    if not isinstance(x,dict):raise ValueError()
    hours=x.get('hours',0)
    if type(hours)!=int or hours not in (0,6,24):raise ValueError()
    ladder=x.get('ladder') is True
    if (hours or ladder) and x.get('authorized') is not True:raise ValueError()
    return dict(ladder=ladder,hours=hours)

def quote(x):
    if not x:return None
    if not isinstance(x,dict) or x.get('currency') not in ('USD','CNY'):raise ValueError()
    a,b=ledger.money(x.get('input')),ledger.money(x.get('output'))
    if a+b<=0:raise ValueError()
    return dict(input=str(a),output=str(b),currency=x['currency'])

def configure(d,opt,label,price=None):
    d['perf']=dict(opt,label=label,price=price)
    d['version']='oneclick-9'
    d['specialVersion']=4
    if opt['ladder']:d['budget']+=8

def speed(r,p):
    if r.get('result')!='通过' or not r.get('stream'):return
    m=ledger.meter(r['usage'],p)
    if m['invalid'] or not m['output'] or not r.get('ms') or any('冲突' in n for n in m['notes']):return
    # End-to-end provider-reported tokens, distinct from visible text and decoder speed.
    r['outputPerSec']=round(m['output']*1000/r['ms'],2)

def timed(rows,threshold):
    good=[r for r in rows if r['result']=='通过' and r.get('ms') is not None]
    def med(k):
        a=[r[k] for r in good if r.get(k)!=None]
        return round(statistics.median(a),2) if a else None
    return dict(n=len(rows),ok=len(good),onTime=sum(r['ms']<=threshold*1000 for r in good),
                ttft=med('ttft'),latency=med('ms'),cps=med('charsPerSecond'),tps=med('outputPerSec'),
                limited=sum(r.get('status')==429 for r in rows))

def build(p,model,token):
    expected=' '.join(str(i) for i in range(1,81))
    prompt=f'Trial {token}. List 1 through 80, separated by single spaces only. No other text.'
    path,b=delivery.stream_request(p,model,[dict(role='user',content=prompt)])
    if p=='chat' and not model.lower().split('/')[-1].startswith(('gpt-','o1','o3','o4')):
        b['max_tokens']=b.pop('max_completion_tokens')
    return path,b,expected

def newrow(d,case,**kw):
    i=len(d['rows'])+1
    return dict(seq=i,attempt=i,model=d['models'][0],kind='专项',task='performance',case=case,protocol=d['protocol'],
                time=datetime.now().isoformat(),status=None,usage={},ms=None,ttft=None,result='发送中',**kw)

async def request(client,url,key,r,packet,consume,mock=None,stream=True):
    path,b,expected=packet
    p=r['protocol']
    start=time.monotonic()
    try:
        async with asyncio.timeout(90):
            if mock:
                resp=mock(p,expected,stream,False,None,False)
                out,_=await consume(resp,p,r,start)
            else:
                async with client.stream('POST',url+path,json=b,headers=native.auth(p,key)) as resp:
                    out,_=await consume(resp,p,r,start)
            if r.get('status')==200:
                complete=(r.get('stream')==stream and out.get('terminal_state')==native.END[p] and not out.get('error') and not r.get('diagnosis'))
                if stream:complete=complete and acceptance.sse(p,r) and r.get('ttft') is not None
                r['result']=('通过' if (out.get('content') or '').strip()==expected else '内容不符') if complete else '协议未完成'
            elif r['result']=='发送中':r['result']='状态异常'
    except (TimeoutError,httpx.TimeoutException):r.update(result='请求超时',diagnosis='请求超时')
    except Exception:r.update(result='连接或解析失败',diagnosis='连接或解析失败')
    finally:r['ms']=delivery.ms(start)
    speed(r,p)

async def wait(event,seconds):
    try:await asyncio.wait_for(event.wait(),seconds)
    except TimeoutError:return False
    return True

def blocked(rows):
    return any(r.get('diagnosis') in diagnosis.BLOCK or r.get('status') in (401,402,403,429)
               or 300<=(r.get('status') or 0)<400 for r in rows)

async def ladder(d,url,key,event,save,consume,client,mock=None):
    cfg=d['perf']
    async def wave(n,recovery=False):
        if not mock:await asyncio.to_thread(transport.check_destination,url,[urlsplit(url).hostname],allow_http=d.get('httpConfirmed',False))
        guard=limits.current.get()
        prior=(guard.input,guard.amount,guard.calls) if guard else None
        if event.is_set():return []
        work=[]
        d['phase']='限流后单次恢复检查' if recovery else f'阶梯并发 · {n} 路'
        for _ in range(n):
            packet=build(d['protocol'],d['models'][0],secrets.token_hex(6))
            if not mock and not limits.permit(packet[1]):
                if work:del d['rows'][-len(work):]
                if guard:
                    guard.input,guard.amount,guard.calls=prior
                    guard.publish()
                return []
            r=newrow(d,d['phase'],level=0 if recovery else n)
            d['rows'].append(r)
            work.append((r,packet))
        save(d)
        start=time.monotonic()
        async with asyncio.TaskGroup() as group:
            for r,packet in work:group.create_task(request(client,url,key,r,packet,consume,mock))
        duration=delivery.ms(start)
        for r,_ in work:r['waveMs']=duration
        save(d)
        return [r for r,_ in work]
    early=d['rows'][-1:] if d['rows'] and d['rows'][-1].get('status')==429 else []
    for n in ((0,) if early else LEVELS):
        if not early and not mock and await wait(event,3):return
        rows=early or await wave(n)
        if not rows:return
        limited=[r for r in rows if r.get('status')==429 and r.get('diagnosis')=='限流']
        if limited and not blocked([r for r in rows if r not in limited]):
            retry=max(10,max(r.get('retryAfter',30) for r in limited))
            cfg.update(retrySeconds=retry,recovery='等待恢复')
            if retry>300 or any(r.get('retryUnknown') for r in limited):
                cfg['recovery']='等待超限或时间不明，未重试'
                return
            d['phase']=f'限流冷却 · {retry} 秒'
            save(d)
            if not mock and await wait(event,retry):
                cfg['recovery']='已取消恢复检查'
                return
            probe=await wave(1,True)
            cfg['recovery']='单次恢复成功' if probe and probe[0]['result']=='通过' else '未确认恢复'
            return
        if blocked(rows) or any(r['result']!='通过' or r['ms']>d['rules']['seconds']*1000 for r in rows):
            cfg['stop']='当前档出现错误或超时，未继续升档'
            return

def summarize(d):
    rows=d['rows']
    threshold=d['rules']['seconds']
    data=dict(base=timed([r for r in rows if r.get('code') in SPEED],threshold),levels=[])
    for n in LEVELS:
        wave=[r for r in rows if r.get('level')==n and r.get('waveMs') is not None]
        if len(wave)!=n:continue
        t=timed(wave,threshold)
        elapsed=wave[0]['waveMs']
        data['levels'].append(dict(t,level=n,waveMs=elapsed,rps=round(1000*t['ok']/elapsed,3) if elapsed else None))
    return data

def score(d,g):
    detail=summarize(d)
    cfg=d['perf']
    series=d.get('series') or {}
    p=g['parts'][10]
    vals=[]
    base=detail['base']
    if base['n']==3:
        vals.append(('限时交付',base['onTime']/3))
        if base['cps'] is not None:
            vals.append(('正文速度',min(1,base['cps']/20)))
    if detail['levels']:
        waves=detail['levels']
        vals.append(('阶梯按时',sum(t['onTime'] for t in waves)/sum(t['n'] for t in waves)))
        if any(t['limited'] for t in waves) and cfg.get('recovery') in ('单次恢复成功','未确认恢复'):
            vals.append(('恢复',int(cfg['recovery']=='单次恢复成功')))
    if series.get('samples',0)>=3:
        vals.append(('持续按时',series['onTime']/series['samples']))
        if series['onTime']*2<series['samples']:g['caps'].append('持续按时交付不足一半')
    if p['included'] and vals:
        p['value']=round((2*p['value']+5*sum(v for _,v in vals))/(2+len(vals)),2)
        p['desc']+=' · '+' · '.join(f'{k} {v:.0%}' for k,v in vals)
    cache=g['parts'][6]
    if series.get('eligible',0)>=3:
        rate=series['hits']/series['eligible']
        cache['value']=round((cache['value']*.6+rate*2) if cache['included'] else rate*2,2)
        if not cache['included']:cache['max']=2
        cache['included']=True
        cache['desc']+=f' · 持续复用 {rate:.0%}'
    if cfg['ladder'] and (len(detail['levels'])<3 or any(t['ok']<t['n'] for t in detail['levels'])):
        g['reasons'].append('阶梯并发未全部通过')
        if g['label']=='合格':g['label']='待复核'

def cost(d):
    q=d['perf'].get('price')
    if not q:return None
    # Same basket on every endpoint; no currency conversion.
    return float((Decimal(q['input'])*1000+Decimal(q['output'])*500)/1000000)

def compare(reports):
    groups={}
    for d in reports:
        if d.get('perf',{}).get('paired'):groups.setdefault(d['group'],[]).append(d)
    for group in groups.values():
        group.sort(key=lambda x:x['position'])
        eligible=all(d['grade']['points'] is not None for d in group) and len(group)==group[0]['groupSize']
        comparable=eligible and len({(d['protocol'],tuple(d['models']),d['grade']['coverage'],d['check'],d['suiteSeed'],d['depth']['seed'],
            json.dumps(d['acceptance'],sort_keys=True),d['perf']['ladder'],d['perf']['hours'],
            (d.get('series') or {}).get('samples'),(d.get('series') or {}).get('eligible'),
            tuple((p['name'],p['included'],p['max']) for p in d['grade']['parts'])) for d in group})==1
        prices={d['perf']['price']['currency'] for d in group if d['perf'].get('price')}
        ranked=comparable and len(prices)==1 and all(cost(d) for d in group)
        cheapest=min(cost(d) for d in group) if ranked else None
        items=[]
        for d in group:
            s=d['performance']['base']
            amount=cost(d)
            grade=d['grade']
            ratio=round(grade['points']/amount,2) if ranked else None
            index=round(.9*grade['points']+10*cheapest/amount,2) if ranked else None
            items.append(dict(index=index,label=d['perf']['label'],protocol=d['protocol'],score=grade['points'],labelGrade=grade['label'],
                coverage=grade.get('coverage'),ttft=s['ttft'],cps=s['cps'],tps=s['tps'],onTime=s['onTime'],samples=s['n'],
                price=amount,currency=(d['perf'].get('price') or {}).get('currency'),value=ratio,
                paid=(d.get('settlements') or [{}])[-1].get('status','未对账')))
        if ranked:items.sort(key=lambda t:t['index'],reverse=True)
        for d in group:d['comparison']=dict(items=items,ranked=ranked,comparable=comparable)

def packets(w,i):
    prefix=hashlib.sha256(f"{w['id']}:{i}".encode()).hexdigest()
    yield build(w['protocol'],w['model'],prefix[:12])
    if w['cache']:
        example=dict(protocol=w['protocol'],models=[w['model']],id=prefix,rules=w['rules'])
        # Vary only a short, equal-length tail. A replay of the cold answer must fail.
        for c,ans in zip(('cold','hot'),('A','B')):
            req,_,_=special.build(example,c)
            p,b=w['protocol'],req['body']
            tail='Return '+ans+' only.'
            if p=='messages':
                blocks=b['messages'][0]['content']
                blocks[0]['text']=blocks[0]['text'].rsplit('\n',1)[0]
                blocks.append(dict(type='text',text=tail))
            elif p=='gemini':
                part=b['contents'][0]['parts'][0]
                part['text']=part['text'].rsplit('\n',1)[0]+'\n'+tail
            else:
                msg=b['input' if p=='responses' else 'messages'][0]
                msg['content']=msg['content'].rsplit('\n',1)[0]+'\n'+tail
            yield req['path'],b,ans

def planned(d):
    cfg=d['perf']
    cache='cold' not in d['acceptance']['skip']
    rounds=cfg['hours']+1
    return dict(id=secrets.token_hex(8),report=d['id'],series=True,live=True,model=d['models'][0],
        protocol=d['protocol'],rules=d['rules'],cache=cache,threshold=d['rules']['seconds'],interval=3600,
        cycles=rounds,limit=rounds*(3 if cache else 1),rows=[],alerts=[],alarm=False,failures=0,
        created=datetime.now().isoformat(),expiry=time.time()+3600*(rounds+1),next=time.time(),state='运行中')

def reserve_series(d,w):
    guard=limits.current.get()
    if not guard:return False
    trial=copy.copy(guard)
    trial.report=None
    for packet in packets(w,0):
        for _ in range(w['cycles']):
            if not trial.reserve(packet[1]):return False
    guard.amount,guard.input,guard.calls=trial.amount,trial.input,trial.calls
    guard.report=d
    guard.publish()
    return True

async def monitor(w,url,key,event,active,consume,save):
    for i in range(w['cycles']):
        w['next']=time.time()+(w['interval'] if i else 0)
        save(w)
        while True:
            if event.is_set():w['state']='已暂停';return
            if time.time()>=w['expiry']:w['state']='已到期';return
            delay=max(w['next']-time.time(),1 if active else 0)
            if delay<=0:break
            await wait(event,min(delay,60))
        active[w['id']]=event
        w['next']=None
        try:
            async with httpx.AsyncClient(timeout=45,trust_env=False,follow_redirects=False) as client:
                for j,packet in enumerate(packets(w,i)):
                    if event.is_set() or (j and await wait(event,3)):
                        w['state']='已暂停';return
                    await asyncio.to_thread(transport.check_destination,url,[urlsplit(url).hostname])
                    if event.is_set():w['state']='已暂停';return
                    row=newrow(dict(rows=w['rows'],models=[w['model']],protocol=w['protocol']),('定时流式','缓存冷读','缓存复读')[j],cycle=i,part=j)
                    row['epoch']=time.time()
                    w['rows'].append(row)
                    save(w)
                    await request(client,url,key,row,packet,consume,stream=j==0)
                    if j==0:
                        issue=row['result']!='通过' or row['ms']>1000*w['threshold']
                        if issue!=w['alarm']:
                            w['alerts'].append(dict(seq=row['seq'],time=row['time'],message='超时或交付失败' if issue else '恢复'))
                        w['alarm']=issue
                        w['failures']=w['failures']+1 if issue else 0
                    if blocked([row]) or w['failures']>=3:
                        w['state']='安全暂停';return
                    save(w)
                    if row['result']!='通过':break
        finally:active.pop(w['id'],None)
    w['state']='已完成'

def series_summary(w):
    ticks=[r for r in w['rows'] if r['part']==0 and r['result']!='发送中']
    hits=eligible=streak=longest=0
    for tick in ticks:
        streak=0 if tick['result']=='通过' and tick['ms'] is not None and tick['ms']<=1000*w['threshold'] else streak+1
        longest=max(streak,longest)
        pair=[r for r in w['rows'] if r['cycle']==tick['cycle'] and r['part'] in (1,2) and r['result']=='通过']
        if len(pair)!=2:continue
        a,b=[ledger.meter(r['usage'],w['protocol']) for r in pair]
        if any(m['invalid'] or m['cache']==None or not m['input'] for m in (a,b)):continue
        if a['cache']>=128 or a['input']!=b['input']:continue
        eligible+=1
        hits+=b['cache']>=.7*b['input']
    t=timed(ticks,w['threshold'])
    span=round((ticks[-1]['epoch']-ticks[0]['epoch'])/3600,2) if ticks else 0
    return dict(t,interval95=stats.wilson_interval(t['onTime'],len(ticks)),samples=len(ticks),span=span,longest=longest,hits=hits,eligible=eligible,state=w['state'],
                cache=w['cache'],cycles=w['cycles'],next=w.get('next'),latencyStats=delivery.metrics(ticks,w['threshold']))

def prepare(x,url,selected,prior,resolve,profile,cfg):
    from . import queueing
    opt=options(x.get('performance',{}))
    peers=x.get('peers',[])
    if not isinstance(peers,list) or len(peers)>2 or (peers and len(selected)!=1):raise ValueError()
    entries=[(url,x['key'].strip(),selected,quote(x.get('quote')))]
    for peer in peers:
        if not isinstance(peer,dict):raise ValueError()
        k=peer['key'].strip()
        u,other=resolve(dict(_queue=True,key=k,ticket=peer['ticket'],models=[selected[0][0]]))
        if not k or any((urlsplit(u).hostname,urlsplit(u).port or 443)==(urlsplit(a).hostname,urlsplit(a).port or 443) or k==b for a,b,_,_ in entries):raise ValueError()
        entries.append((u,k,other,quote(peer.get('quote'))))
    if any(not u.startswith('https://') for u,_,_,_ in entries) and (peers or opt['hours'] or opt['ladder']):raise ValueError()
    if 'amount' in cfg:
        for _,_,_,q in entries:
            if q and (q['currency']!=cfg['currency'] or any(Decimal(q[k])>Decimal(cfg[k]) for k in ('input','output'))):raise ValueError()
    group=secrets.token_hex(8)
    jobs=[]
    routes={}
    for idx,(u,k,chosen,price) in enumerate(entries):
        _,batch=queueing.prepare(chosen,u,'真实调用',prior,profile)
        for d,paths in batch:
            routes[d['id']]=(u,k)
            configure(d,opt,chr(65+idx)+' · '+(urlsplit(u).hostname or '')+' '+d['channel'][:6],price)
            d['group']=group
            if peers:
                d['perf']['paired']=True
                d.update(position=idx+1,groupSize=len(entries))
                for doc,_ in paths:
                    doc['suiteSeed']=jobs[0][0]['suiteSeed'] if jobs else d['suiteSeed']
                    doc['depth']['seed']=jobs[0][0]['depth']['seed'] if jobs else d['depth']['seed']
                    doc['baseline']=None
                    doc['depth']['history']=[]
                d['name']=d['perf']['label']+' · '+d['models'][0]
            jobs.append((d,paths))
    return group,jobs,routes
