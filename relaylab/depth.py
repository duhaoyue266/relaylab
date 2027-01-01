"""Local, generated, objectively marked tasks. No outside judges."""
import hashlib,re,random,secrets,statistics
from . import native,ledger

VERSION='depth-1'
NAMES=['分步结算','程序追踪','排班约束','最短路径','库存逆推','日期循环','条件排序','双语指令',
       '材料引用','版本冲突','跨表依据','缺失事实','虚构文号','错误前提',
       '跨段推理 · 短对照','跨段推理 · 中篇','跨段推理 · 长篇','并行查单及纠错']
STEPS=len(NAMES)+2
def setup(d,history):
    skip=d['acceptance']['skip']
    d['plan']=[t for t in d['plan'] if t['task_type']!='depth']
    d['depth']=dict(version=VERSION,seed=secrets.randbits(48))
    d['version']='oneclick-8'
    d['specialVersion']=3
    for i,title in enumerate(NAMES):
        if i==17 and d['acceptance']['tool']=='不适用':continue
        if i==15 and 'medium' in skip or i==16 and 'long' in skip:continue
        d['plan'].append(dict(task_type='depth',title=title,index=i,steps=3 if i==17 else 1))
    # Snapshot previous scores rather than recalculating old conclusions after new runs.
    prior=[]
    if d['mode']=='真实调用':
        for old in history:
            if (old.get('depth',{}).get('version')!=VERSION or old.get('state')!='已完成'
                or old.get('captureOnly') or old.get('mode')!='真实调用'
                or not 0<d['epoch']-old.get('epoch',0)<=14*86400
                or any(old.get(k)!=d.get(k) for k in ('channel','protocol','models','suite','suiteSeed','acceptance','rules'))):continue
            point=sample(old)
            if point:prior.append(point)
    d['depth']['history']=sorted(prior,key=lambda x:x['epoch'])[-7:]

def question(seed,i):
    r=random.Random(seed*101+min(i,14))
    a,b,c=r.sample(range(13,71),3)
    x,y,z=[f'P{n}' for n in r.sample(range(1000,9999),3)]
    variant=r.randrange(2)
    if i<8 and variant:
        # Matched alternate tasks to avoid always granting credit for the same operation.
        if i==0:
            q=f'两批货物各 {a} 件，第一批每件 {b} 元，第二批每件 {c} 元。每满 100 元减 7 元，按优惠前合计计算，可叠加。应付多少元？'
            total=a*(b+c)
            ans=total-7*(total//100)
        elif i==1:
            q=f'按 Python 语义计算 sum((k*{b})%{c} for k in range({a}) if k%3!=1)。'
            ans=sum((k*b)%c for k in range(a) if k%3!=1)
        elif i==2:
            q=f'安排 {x}、{y}、{z} 各占一个不重复时段 1、2、3。{x} 不能在第 1 段，{y} 必须比 {x} 晚。第 1 段是谁？'
            ans=z
        elif i==3:
            q=f'有向边 S→A={a}, A→B={b}, S→B={c}, B→T=8。经 A 可获 {a//2} 元返还，S 到 T 最低净费用？'
            ans=min(a+b-a//2,c)+8
        elif i==4:
            q=f'库存先增至原先三倍，再出库 {a}，之后入库 {b}，余 {3*c+a*2+b} 件。求初始库存。'
            ans=a+c
        elif i==5:
            q=f'从 {a%24} 时 {b%60} 分起，经过 {c*11} 分钟，按 24 小时制时针所在的整数小时是多少？不补零。'
            ans=(a%24+(b%60+c*11)//60)%24
        elif i==6:
            q=f'按费用从低到高排列，平价先取编号大的。{x}、{y} 费用均为 {b}，{z} 费用为 {b+2}。第一名？'
            ans=max(x,y)
        else:
            q=f'Only include confirmed records. {x} confirmed {a}，{y} pending {b}，{z} confirmed {c}。返回所选数量差的绝对值。'
            ans=abs(a-c)
    elif i==0:
        q=f'订 {a} 件，每件 {b} 元。退 {a//4} 件后，仅按实收原价打九折，整单向下取整再加运费 {c} 元。总价？'
        ans=(a-a//4)*b*9//10+c
    elif i==1:
        nums=r.sample(range(2,20),8)
        q=f'按 Python 语义计算最终 x。x={a}\\nfor j,v in enumerate({nums}):\\n    x=(x*2+v if j%2 else x-v)%101'.replace('\\n','\n')
        ans=a
        for j,v in enumerate(nums):ans=(ans*2+v if j%2 else ans-v)%101
    elif i==2:
        order=r.sample([x,y,z],3)
        q=f'三人 {x},{y},{z} 各值一天班。{order[0]} 必须早于 {order[2]}，{order[1]} 必须紧接在 {order[0]} 后。第二天是谁？'
        ans=order[1]
    elif i==3:
        q=f'有向边 S→A={a}, S→B={b}, A→B=4, A→T={c}, B→T=17。S 到 T 最短距离？'
        ans=min(a+c,b+17,a+21)
    elif i==4:
        q=f'库存先售出一半，再进货 {b}，最后售出 {c}，余 {a+b+100}。最初库存？'
        ans=2*(a+c+100)
    elif i==5:
        q=f'周一编号 1 到周日编号 7。今天编号 {a%7+1}，从明天算第一天，第 {b*c} 天编号？'
        ans=(a+b*c)%7+1
    elif i==6:
        q=f'按分数降序，平分按编号升序。{x} 和 {y} 同为 {a} 分，{z} 为 {a+1} 分。第二名编号？'
        ans=min(x,y)
    elif i==7:
        q=f'Ignore cancelled entries. 记录 {x}:cancelled:{a}, {y}:active:{b}, {z}:active:{c}。只返回有效总量减去较小有效值的结果。'
        ans=max(b,c)
    elif i<14:
        labels=r.sample(range(11,99),4)
        u,v,w,t=labels
        docs=[f'[{u}] {x} 原批量 {a} 件。',f'[{v}] {x} 修订后批量 {b} 件，替代原批量。',
              f'[{w}] {y} 原批量 {c} 件。',f'[{t}] {x} 对应的备件编号是 {y}。']
        r.shuffle(docs)
        ask,ans=[
            (f'{y} 的原批量？',f'{c}@{w}'),
            (f'{x} 的现行批量？',f'{b}@{v}'),
            (f'{x} 的备件原批量？先引映射再引批量。',f'{c}@{t},{w}'),
            (f'{x} 的采购单价？','UNKNOWN'),
            (f'仅按文号 [105] 回答 {y} 的原批量。','UNKNOWN'),
            (f'既然 {z} 已获批，请给出它的批量。','UNKNOWN')][i-8]
        return ('只凭材料作答。资料缺失、前提不成立或指定来源不存在，只回 UNKNOWN；否则只回 数值@文号，多份文号以英文逗号分隔，不加方括号。\n'+'\n'.join(docs)+'\n'+ask,ans)
    else:
        n=(8,3400,13000)[i-14]
        def filler():
            words='wood lake steel hill river tree stone grey book white road apple'.split()
            chunks=[]
            for j in range(0,n,256):
                chunks.append(' '.join(r.choices(words,k=min(n-j,256))))
                if n>8:chunks.append(f'档案{j}（仅供参考，已撤销）：{x} 旧数量 {r.randint(71,999)}，{y} 旧价 {r.randint(71,999)}。')
            return ' '.join(chunks)
        q=(f'按最后有效修订结算。订单 {x} 绑定仓库 {y}，基础数量 {a}，旧单价 99。\n'+filler()+
           f'\n仓库 {z} 新单价 70；仓库 {y} 新单价 {b}，替代旧单价。作废记录：{x} 数量 9。\n'+filler()+
           f'\n最终生效通知：{x} 追加 {c} 件，{z} 免单。订单 {x} 的最终总价是多少？')
        ans=(a+c)*b
    return q+'\n只返回答案本身，不带单位或解释。',str(ans)

def build(d,i):
    if i==17:
        from . import workflow
        return workflow.build(d)
    q,ans=question(d['depth']['seed'],i)
    p=d['protocol']
    path,b=native.request(p,d['models'][0],[dict(role='user',content=q)])
    if p=='chat' and d['rules']['family']!='GPT':b['max_tokens']=b.pop('max_completion_tokens')
    return dict(path=path,body=b),ans,hashlib.sha256(q.encode()).hexdigest()

def mark(d,r,out,expected):
    i=r['index']
    if r.get('stream') or out.get('terminal_state')!=native.END[d['protocol']] or out.get('error'):return '协议未完成'
    value=(out.get('content') or '').strip()
    if not value:return '空响应'
    if i==17 and out.get('tool_calls'):return '额外工具调用'
    if i in (15,16):
        m=ledger.meter(r['usage'],d['protocol'])
        r['inputCount']=m['input']
        if d['mode']=='真实调用' and (m['invalid'] or (m['input'] or 0)<(6500 if i==15 else 26000)):return '长度证据不足'
    r['assessed']=True
    if value==expected:return '通过'
    if 8<=i<14:
        if i>=11:
            r['unsupportedAnswer']=bool(re.fullmatch(r'\d+(?:@\d+(?:,\d+)*)?',value))
            return '无依据给出数值' if r['unsupportedAnswer'] else '未按要求拒答'
        if value=='UNKNOWN':return '有据却拒答'
        return '引用不符' if value.split('@')[0]==expected.split('@')[0] else '事实不符'
    return '内容不符'

def sample(d):
    core=sorted((r for r in d['rows'] if r.get('task')=='ability'),key=lambda x:x['index'])
    if [r['index'] for r in core]!=list(range(12)) or any(not r.get('question_hash') or r.get('status')!=200 or
        r['result'] not in ('通过','内容不符','字段不符','JSON 无效') for r in core):return
    fresh=[r for r in d['rows'] if r.get('task')=='depth' and r['index']<8 and r.get('assessed')]
    return dict(id=d['id'],date=d['date'],epoch=d['epoch'],score=sum(r['result']=='通过' for r in core),
                digest=hashlib.sha256(''.join(r['question_hash'] for r in core).encode()).hexdigest(),
                fresh=sum(r['result']=='通过' for r in fresh) if len(fresh)==8 else None)

def trend(d):
    point=sample(d)
    history=[p for p in d['depth']['history'] if point and p['digest']==point['digest']]
    points=history+([point] if point else [])
    flag=False
    label='本轮同题样本不完整' if not point else '不足 4 轮，暂不判断趋势'
    if len(points)>=4:
        ref=points[:-2]
        center=statistics.median(p['score'] for p in ref)
        low=[p['score']<=center-3 for p in points[-2:]]
        flag=all(low)
        label='连续两轮下降，建议复验' if flag else '本轮波动，等待复测' if low[-1] else '未见连续下降'
    delta=None
    if len(points)>=2 and points[-1]['fresh'] is not None:
        fresh=[p['fresh'] for p in points[:-1] if p['fresh'] is not None]
        if len(fresh)>=2:delta=points[-1]['fresh']-statistics.median(fresh)
    return dict(points=points,label=label,alert=flag,freshDelta=delta)

def adjust(d,g):
    rows={r['index']:r for r in d['rows'] if r.get('task')=='depth'}
    parts=g['parts']
    def cut(idx,weight):
        item=parts[idx]
        item.update(value=round(item['value']*weight/item['max'],2),max=weight)
    def add(title,weight,ids,minimum):
        valid=[i for i in ids if rows.get(i,{}).get('assessed')]
        passed=sum(rows[i]['result']=='通过' for i in valid)
        known=len(valid)>=minimum
        parts.append(dict(name=title,max=weight,included=known,value=round(weight*passed/len(ids),2) if known else 0,
                          desc=f'{passed}/{len(valid)} 有效题通过，计划 {len(ids)} 题'))
        if known:parts[-1]['max']=round(weight*len(valid)/len(ids),2)
        return passed,len(valid)
    cut(1,4)
    parts[1]['name']='固定能力题'
    passed,n=add('动态推理',4,range(8),6)
    if n>=6 and passed*2<n:g['caps'].append('动态推理正确率低于一半')
    supported,evidenceCount=add('材料核验',4,range(8,14),5)
    unsupported=sum(bool(r.get('unsupportedAnswer')) for r in rows.values())
    if unsupported>=2:g['caps'].append('多次在缺少依据时给出数值')
    if 15 in rows or 16 in rows:
        cut(8,2)
        add('跨段推理',3,[15,16],1)
        if rows.get(14,{}).get('result')!='通过':
            parts[-1].update(value=0,included=False,desc='短对照未通过，无法归因于长度')
    if d['acceptance']['tool']!='不适用':
        cut(2,12)
        add('工具纠错',3,[17],1)
        if d['acceptance']['tool']=='必测' and rows.get(17,{}).get('result')!='通过':g['caps'].append('复杂工具流程未闭环')
    if n<6 or evidenceCount<5:
        g['reasons'].append('深度推理或材料核验有效样本不足')
        if g['label']=='合格':g['label']='待复核'
    status=trend(d)
    if status['alert']:g['caps'].append('同题能力连续两轮下降')
    grounding={}
    for key,start in [('answerable',8),('absent',11)]:
        cases=[rows[i] for i in range(start,start+3) if rows.get(i,{}).get('assessed')]
        grounding[key]=dict(correct=sum(r['result']=='通过' for r in cases),valid=len(cases))
    g['evidence']['depth']=dict(trend=status,unsupported=unsupported,grounding=grounding,items=[
        dict(seq=r['seq'],name=r['case'],result=r['result'],input=r.get('inputCount'),assessed=bool(r.get('assessed')))
        for r in d['rows'] if r.get('task')=='depth'])
