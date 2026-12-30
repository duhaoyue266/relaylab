"""Append-only reference batches and independently repeatable comparisons."""
import asyncio,hashlib,json,re,secrets,time
from datetime import datetime
from urllib.parse import urlsplit
from fastapi import HTTPException,Request
from . import pair,native,fingerprint

TTL=14*86400
VERSION='prefs-v2'
def identity(rows):
    return sorted(set(r['returned_hash'] for r in rows if r.get('returned_hash')))

def valid(d):
    rows=d['rows']
    return (d['state']=='已完成' and len(rows)==20 and len({r['input_hash'] for r in rows})==20
            and all(r['valid'] and 'choice' in r for r in rows))

def comparison(base,d):
    if not valid(base) or not valid(d):return dict(verdict='有效样本不足')
    if any(base[k]!=d[k] for k in ('protocol','model','live','version','region')):raise ValueError('基线条件不匹配')
    paired=[]
    for a,b in zip(base['rows'],d['rows']):
        if a['input_hash']!=b['input_hash'] or a['pair']!=b['pair']:raise ValueError('题面或协议变化')
        paired.extend([dict(a,side='official'),dict(b,side='relay')])
    s=fingerprint.analysis(dict(rows=paired,limit=40))
    s['versionChange']=identity(base['rows'])!=identity(d['rows'])
    return s

def eligibility(base,all_runs):
    if base['version']!=VERSION or not valid(base):return '不可用'
    if time.time()-base['ts']>=TTL:return '已过期'
    if base['live'] and (len(identity(base['rows']))!=1 or not all(r.get('returned_hash') for r in base['rows'])):return '原厂版本不明'
    checks=[x for x in all_runs if x['parent']==base['id'] and x['action']=='calibrate']
    if not checks:return '待复采'
    latest=max(checks,key=lambda d:d['ts'])
    s=latest.get('stats',{})
    if not valid(latest) or s.get('p',0)<.05 or s.get('versionChange',True):return '复采异常'
    if time.time()-latest['ts']>=3*86400:return '需更新复采'
    return '可筛查'

def register(app,db,active,consume):
    db.execute('CREATE TABLE IF NOT EXISTS reference_runs(id TEXT PRIMARY KEY,data TEXT)')
    def save(d):
        with db:db.execute('insert or replace into reference_runs values (?,?)',(d['id'],json.dumps(d)))
    def runs():
        return [json.loads(data) for data, in db.execute('select data from reference_runs order by rowid desc')]
    for d in runs():
        if d['state']=='运行中':
            d['state']='服务中断'
            save(d)

    @app.get('/references')
    async def listing():
        all_runs=runs()
        for d in all_runs:
            if d['action']=='capture':d['eligibility']=eligibility(d,all_runs)
        return all_runs

    async def work(d,x,event,base):
        try:
            async with asyncio.timeout(3600):
                await pair.execute(d,x,event,save,consume)
            if base:
                s=d['stats']=comparison(base,d)
                if d['action']=='calibrate':
                    s['verdict']='参考复采未发现明显差异' if s.get('p',0)>=.05 and not s.get('versionChange') else '复采异常，暂停筛查'
                elif d['gate']!='可筛查' or eligibility(base,runs())!='可筛查':
                    s['verdict']='参考未就绪，停止判读'
                elif s.get('p') is not None:
                    s['verdict']='行为偏离，待跨期复验' if s['p']<.05 else '本批未检出显著偏离'
            if valid(d):
                d['digest']=hashlib.sha256(json.dumps(d['rows'],sort_keys=True).encode()).hexdigest()
        except TimeoutError:d['state']='已超时'
        except Exception:d['state']='复核失败'
        finally:
            active.pop(d['id'],None)
            save(d)

    @app.post('/references')
    async def launch(req:Request):
        x=await req.json()
        if active:raise HTTPException(409,'已有运行中任务')
        action=x.get('action')
        base=None
        gate=None
        if action=='capture':
            model=x.get('model','').strip()
            p=x.get('protocol')
            live=x.get('live') is True
            region=x.get('region','').strip() or 'local'
            if not re.fullmatch(r'[A-Za-z0-9._-]{1,32}',region) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,90}',model) or model.startswith('sk-') or p not in native.ROOT:
                raise HTTPException(400,'请输入有效型号、协议与区域代号')
        elif action in ('calibrate','compare'):
            all_runs=runs()
            base=next((b for b in all_runs if b['action']=='capture' and b['id']==x.get('parent')),None)
            if not base:raise HTTPException(404,'未找到基线')
            gate=eligibility(base,all_runs)
            if gate in ('不可用','已过期','原厂版本不明') or (action=='compare' and gate!='可筛查'):
                raise HTTPException(400,'请先完成有效原厂采集与复采')
            p,model,live,region=[base[k] for k in ('protocol','model','live','region')]
        else:raise HTTPException(400,'未知任务')
        ref=action!='compare'
        target=native.ROOT[p] if ref else x.get('target','').rstrip('/')
        if live:
            if x.get('confirm') is not True or not x.get('key','').strip():raise HTTPException(400,'请确认限额与授权')
            if not re.fullmatch(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?',target):raise HTTPException(400,'请使用 HTTPS 根地址')
        d=dict(id=secrets.token_hex(8),version=VERSION,model=model,models=[model],protocol=p,live=live,
               date=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),ts=time.time(),region=region,
               target=native.ROOT[p] if ref and live else (hashlib.sha256(target.encode()).hexdigest()[:12] if live else '本地模拟'),
               variant=base.get('variant',0) if base else int(not live and x.get('variant')==1),
               profile='fingerprint',parent=base['id'] if base else None,gate=gate,action=action,
               single='official' if ref else 'relay',state='运行中',limit=20,rows=[],
               seeds=[r['seed'] for r in base['rows']] if base else [],same=not live and x.get('same') is True,
               mode='真实调用' if live else '隔离模拟')
        save(d)
        event=active[d['id']]=asyncio.Event()
        inputs={'target':target,('refkey' if ref else 'relaykey'):x.get('key','')}
        asyncio.create_task(work(d,inputs,event,base))
        return {'id':d['id']}

