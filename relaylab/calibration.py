"""Google-only reference acquisition. Keys live only in the current request/task."""
from . import bank,native,queueing,standards,diagnosis

COST=bank.SIZE+3
GOOGLE=native.ROOT['gemini']

def prepare(selected,url,rounds,index=None):
    if url!=GOOGLE or type(rounds)!=int or rounds not in (1,2,19,3,-1):raise ValueError()
    if not 1<=len(selected)<=4 or (rounds==3 and len(selected)!=2):raise ValueError()
    for model,opt,paths in selected:
        if not model.startswith('gemini-') or '/' in model or len(paths)!=1:raise ValueError()
        plan=paths[0][0]
        if plan['protocol']!='gemini' or plan['kind']!='enroll':raise ValueError()
    if rounds==19:
        if len(selected)!=1:raise ValueError()
        ref=(index or {}).get(('gemini',selected[0][0]),{})
        if not ref.get('profile',{}).get('eligible') or ref.get('calibration'):raise ValueError()
    holdout=rounds==-1
    if holdout:rounds=1
    group,jobs=queueing.prepare(selected*rounds,url,'真实调用',[])
    for i,(d,_) in enumerate(jobs):
        d.pop('depth',None)
        if holdout or (rounds==3 and i>=4):d['reservedBlind']=True
        d.update(captureOnly=True,budget=COST,limit=3,version='capture-1',
                 name=f"{d['models'][0]} · 原厂采集 {1+i//len(selected)}/{rounds}")
        if rounds==19:
            d.update(expectedVersion=ref['targetVersion'],trainingExpiry=ref['expiry'])
        d['plan']=[t for t in d['plan'] if t['task_type']=='meter']
    return group,jobs

def annotate(d):
    d['diagnostics']=diagnosis.describe(d)
    state=d['state']
    success=state=='已完成' and d.get('enrolled')
    label='已入库' if success else state if state in ('运行中','排队中') else '未入库'
    n=sum(r.get('valid') is True for r in d['rows'])
    counts=standards.readings(d)
    token=' / '.join(str(x) if x!=None else '—' for x in counts)
    reasons=d.get('diagnostics',[])[:1] if not success else []
    info=f'有效指纹 {n}/{bank.SIZE} · 三档输入 {token}'
    if d.get('reservedBlind'):info='盲测留出 · 不参与训练 · '+info
    if d.get('transferred'):info='管理员迁入 · '+info
    if not success and label=='未入库':info+=' · '+state+'，请检查有效题数和返回版本'
    if d.get('captureWarning'):reasons=[d['captureWarning']]
    d['grade']=dict(points=None,label=label,version='capture-1',reasons=reasons or [info],detail=info)

def inventory(groups,index):
    result=[]
    for key,rows in groups.items():
        p,m=key
        b=index.get(key,{})
        cal=b.get('calibration') or {}
        label='等待第二轮'
        if len(rows)>=2:label='返回版本变化' if rows[0]['version']!=rows[1]['version'] else '稳定题不足'
        if 'stable' in b:label='同型号稳定参考'
        if 'profile' in b:label='双参考 · 已校准' if cal else '双参考 · 试用阈值'
        same=0
        for row in rows:
            if row['version']!=rows[0]['version']:break
            same+=1
        result.append(dict(protocol=p,model=m,rounds=same,status=label,version=rows[0]['version'],
            peer=b.get('b'),n=b.get('held',0),threshold=b.get('threshold'),valid=cal.get('n',0),
            token=same>=2 and bool(rows[0].get('meter')) and rows[0].get('meter')==rows[1].get('meter'),
            items=len(b.get('stable',b.get('profile',{}).get('items',[]))),
            expiry=b.get('expiry',rows[0]['ts']+72*3600)))
    return sorted(result,key=lambda x:(x['protocol']!='gemini',x['model']))
