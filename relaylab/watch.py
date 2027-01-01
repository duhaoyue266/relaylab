"""Local bounded synthetic monitoring, no credentials on disk."""
import asyncio,contextvars,json,re,time,secrets
from datetime import datetime
from urllib.parse import urlsplit
import httpx
from fastapi import Request,HTTPException
from . import native,delivery,acceptance,performance
from .transport import check_destination

def now():return datetime.now().isoformat(timespec='seconds')

async def probe(d,key,url,consume,mock,save):
    p=d['protocol']
    seq=len(d['rows'])+1
    r=dict(seq=seq,time=now(),status=None,ms=None,ttft=None,usage={},result='发送中')
    d['rows'].append(r)
    save(d)
    start=time.monotonic()
    text='RL'+secrets.token_hex(5)
    stream=d.get("stream",False)
    path,body=(delivery.stream_request if stream else native.request)(p,d['model'],[{'role':'user','content':'仅回复 '+text}])
    try:
        async with asyncio.timeout(90):
            if d['live']:
                await asyncio.to_thread(check_destination,url,[urlsplit(url).hostname])
                async with httpx.AsyncClient(timeout=45,trust_env=False) as client:
                    async with client.stream('POST',url+path,json=body,headers=native.auth(p,key)) as resp:
                        out,_=await consume(resp,p,r,start)
            else:
                resp=mock(p,text if seq%4!=2 else 'wrong',stream,False,None,False)
                out,_=await consume(resp,p,r,start)
            if r['status']==200:
                r['result']='通过' if bool(r.get('stream'))==stream and (not stream or (acceptance.sse(p,r) and r.get('ttft')!=None and (p!='chat' or out.get('done_seen')))) and out.get('terminal_state')==native.END[p] and not out.get('error') and (out.get('content') or '').strip()==text else '校验失败'
            elif r['result']=='发送中':r['result']='状态异常'
    except (TimeoutError,httpx.TimeoutException):r['result']='超时'
    except Exception:r['result']='连接或解析失败'
    r['ms']=round(1000*(time.monotonic()-start),1)
    return r

def update(d,r):
    issues=r['result']!='通过' or r['ms']>d['threshold']*1000
    if issues!=d['alarm']:
        d['alerts'].append(dict(seq=r['seq'],time=r['time'],message=('恢复' if not issues else ('超过时限' if r['result']=='通过' else r['result']))))
    d['alarm']=issues
    d['failures']=d['failures']+1 if r['result']!='通过' else 0
    if d['failures']>=3 or r['status'] in (401,403,429) or (r['status'] and 300<=r['status']<400):
        d['state']='安全暂停'
    elif len(d['rows'])>=d['limit']:d['state']='已完成'

def register(app,db,active,consume,mock):
    db.execute('CREATE TABLE IF NOT EXISTS watches(id TEXT PRIMARY KEY,data TEXT)')
    workers={}
    def save(d):
        with db:db.execute('insert or replace into watches values(?,?)',(d['id'],json.dumps(d)))
    def fetch():
        return [json.loads(v) for v, in db.execute('select data from watches order by rowid desc')]
    for d in fetch():
        if d['state']=='运行中':
            d.update(state='重启暂停',next=None)
            for row in d['rows']:
                if row['result']=='发送中':row['result']='中断，结算未知'
            save(d)

    async def worker(d,url,key,event):
        try:
            if d.get('series'):return await performance.monitor(d,url,key,event,active,consume,save)
            while d['state']=='运行中':
                if event.is_set():d['state']='已暂停';break
                if time.time()>=d['expiry']:d['state']='已到期';break
                wait=max(d['next']-time.time(),1 if active else 0)
                if wait>0:
                    try:await asyncio.wait_for(event.wait(),min(wait,60))
                    except TimeoutError:pass
                    continue
                active[d['id']]=event
                d['next']=None
                save(d)
                try:r=await probe(d,key,url,consume,mock,save)
                finally:active.pop(d['id'],None)
                update(d,r)
                d['next']=time.time()+d['interval']
                save(d)
        except Exception:d['state']='执行异常'
        finally:
            d['next']=None
            save(d)
            workers.pop(d['id'],None)

    @app.get('/watches')
    async def listing():
        rows=fetch()
        for d in rows:
            if d.get('series'):d['summary']=performance.series_summary(d)
            if d.get('stream'):d['streamStats']=delivery.metrics(d['rows'],d['threshold'])
        return rows

    @app.post('/watches')
    async def control(req:Request):
        x=await req.json()
        if x.get('action')=='pause':
            event=workers.get(x.get('id'))
            if event:event.set()
            return {}
        live=x.get('live') is True
        key=x.get('key','').strip()
        url=x.get('target','').rstrip('/')
        if live and (not key or x.get('confirm') is not True or not re.fullmatch(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?',url)):
            raise HTTPException(400,'请填写已授权的 HTTPS 根地址和临时密钥')
        if workers:raise HTTPException(409,'请先暂停已有监控')
        if x.get('action')=='resume':
            d=next((v for v in fetch() if v['id']==x.get('id')),None)
            if not d or d.get('series') or d['live']!=live or len(d['rows'])>=d['limit'] or time.time()>=d['expiry'] or (live and d['host']!=url):
                raise HTTPException(400,'检查原监控地址、额度与有效期')
            d['failures']=0
        else:
            model=x.get('model','').strip()
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,90}',model) or model.startswith('sk-') or x.get('protocol') not in native.ROOT:raise HTTPException(400,'检查型号与协议')
            if x.get('interval') not in (60,300,900,1800,3600) or x.get('limit') not in (3,6,12,24,48) or x.get('threshold') not in (5,15,30,60):
                raise HTTPException(400,'参数超出允许范围')
            d=dict(id=secrets.token_hex(8),model=model,protocol=x['protocol'],live=live,host=url if live else '本地模拟',
                   expiry=time.time()+86400,created=now(),limit=x['limit'],threshold=x['threshold'],
                   stream=x.get('stream') is True,interval=x['interval'] if live else 2,rows=[],failures=0,alerts=[],alarm=False)
        d.update(state='运行中',next=time.time())
        save(d)
        event=workers[d['id']]=asyncio.Event()
        asyncio.create_task(worker(d,url,key,event))
        return {'id':d['id']}

    def launch(jobs,routes,store):
        for d,_ in jobs:
            cfg=d.get('perf',{})
            if not cfg.get('hours') or d['state']!='已完成':continue
            url,key=routes[d['id']]
            w=performance.planned(d)
            if cfg.get('blocked') or any(performance.blocked([r]) for r in d['rows']):
                cfg['notice']='存在限流或授权异常，未启动持续监控'
            elif len(workers)>=4:
                cfg['notice']='已有 4 个监控，未追加'
            elif not performance.reserve_series(d,w):
                cfg['notice']='剩余预算不足以预留监控费用，未启动'
            else:
                w['host']=cfg['label']
                save(w)
                event=workers[w['id']]=asyncio.Event()
                cfg['watch']=w['id']
                asyncio.create_task(worker(w,url,key,event),context=contextvars.Context())
            store(d)
    return launch
