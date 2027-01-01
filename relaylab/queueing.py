"""A serial group of independent model reports, sharing only a stop event."""
import asyncio,secrets,time
from datetime import datetime
from . import depth,acceptance,diagnosis,engine,planner

def new_report(model,plan,url,mode,group,index,count,budget,prior):
    pack=next(a for a in planner.list_packages() if a['key']=='quick')
    d=dict(id=secrets.token_hex(8),group=group,position=index,groupSize=count,state='排队中',
        date=datetime.now().strftime('%Y-%m-%d %H:%M'),name=model+' · 综合测评',mode=mode,models=[model],
        protocol=plan['protocol'],rows=[],limit=6,plan=list(pack['tasks']),check=plan['kind'],
        budget=budget,calibrationPolicy=1,httpConfirmed=url.startswith('http://'),phase='等待前一型号')
    engine.configure(d,url,prior)
    engine.standards.plan(d,prior)
    d['version']='oneclick-7'
    d['validationVersion']=1
    return d

def prepare(selected,url,mode,prior,profile='auto'):
    group=secrets.token_hex(8)
    jobs=[]
    for idx,(model,opt,paths) in enumerate(selected,1):
        reports=[(new_report(model,plan,url,mode,group,idx,len(selected),opt['limit'],prior),base) for plan,base in paths]
        for report,_ in reports:
            acceptance.configure(report,profile,opt.get('claims',{}))
            depth.setup(report,prior)
            if opt.get('missing'):report['missingModel']=opt['missing']
        d=reports[0][0]
        d['candidates']=[a['protocol'] for a,b in reports]
        jobs.append((d,reports))
    return group,jobs

async def process(group,jobs,url,key,event,active,save,run):
    stop_all=False
    try:
        for i,(d,paths) in enumerate(jobs):
            if isinstance(url,dict):
                target,token=url[d['id']]
                if i and target!=url[jobs[i-1][0]['id']][0]:stop_all=False
            else:target,token=url,key
            if event.is_set() or stop_all:
                d['state']='已取消' if event.is_set() else '前序采集未达标，未执行' if d.get('captureOnly') else '前序鉴权或额度异常，未执行'
                save(d)
                continue
            try:
                d['state']='运行中'
                d['phase']='协议试连'
                save(d)
                if i and d['mode']=='真实调用':
                    try:await asyncio.wait_for(event.wait(),3)
                    except TimeoutError:pass
                if d.get('captureOnly'):
                    if time.time()>=d.get('trainingExpiry',float('inf')):
                        d['state']='训练参考已过期'
                        stop_all=True
                        continue
                    d['epoch']=time.time()
                    await run(d,target,token,event,paths[0][1],stage='capture')
                    stop_all=d['state']!='已完成' or not d.get('enrolled')
                    if not stop_all and d.get('expectedVersion'):
                        if any(r.get('returned_hash')!=d['expectedVersion'] for r in d['rows'] if r.get('pair')):
                            d['captureWarning']='原厂版本变化，已停止后续校准'
                            stop_all=True
                    continue
                for j,(alt,base) in enumerate(paths):
                    if event.is_set():d['state']='已停止';break
                    if j:
                        d.update({k:alt[k] for k in ('protocol','rules','baseline','suiteSeed','check','plan','limit','origin','standard','acceptance','depth')})
                        d['phase']='兼容性复测 · '+diagnosis.NAMES[d['protocol']]
                    before=len(d['rows'])
                    await run(d,target,token,event,base,stage='probe')
                    if d['state']=='预算暂停':break
                    if len(d['rows'])==before:
                        d['state']='已停止' if event.is_set() else '执行异常'
                        break
                    r=d['rows'][-1]
                    if engine.valid(r):
                        d['switched']=bool(j)
                        d['phase']='服务与用量检查'
                        await run(d,target,token,event,base,stage='rest')
                        break
                    r['kind']='兼容复测' if j else '首次试连'
                    r['diagnosis']=diagnosis.reason(r)
                    save(d)
                    if not diagnosis.fallback(r) or j+1==len(paths):
                        d['state']='安全暂停'
                        break
                if d['rows']:
                    last=d['rows'][-1]
                    cfg=d.get('perf',{})
                    if (cfg.get('ladder') and not cfg.get('recovery') and not event.is_set()
                        and last.get('status')==429 and last.get('diagnosis')=='限流'):
                        cfg['blocked']=True
                        saved_state=d['state']
                        d['state']='运行中'
                        await run(d,target,token,event,base=None,stage='recovery')
                        if d['state']=='运行中':d['state']='已停止' if event.is_set() else saved_state
                    stop_all=d.get('perf',{}).get('blocked',False) or last.get('status') in (401,402,429) or last.get('diagnosis') in ('额度不足','限流','认证失败','重定向已阻止')
            except Exception:
                d['state']='执行异常'
                if d.get('captureOnly'):stop_all=True
            finally:
                save(d)
    finally:
        active.pop(group,None)
