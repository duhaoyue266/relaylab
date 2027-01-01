"""One-click policy v4. Evidence belongs to a run, never to the model name alone."""
import hashlib,json,random,re,time,math
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from . import native,ledger,secondary,standards

VERSION='trust-4'
SUITE='ability-1'
NAMES=['数值核算','条件推理','程序阅读','结构抽取','约束执行','跨段召回']
PROVIDERS={'api.openai.com':'OpenAI','api.anthropic.com':'Anthropic','generativelanguage.googleapis.com':'Gemini Developer API','openrouter.ai':'OpenRouter'}
SIGNALS={'anthropic-ratelimit-requests-limit':'Anthropic 兼容','openai-processing-ms':'OpenAI 兼容','x-goog-request-id':'Google 兼容','x-oneapi-request-id':'One API 网关','x-new-api-version':'New API 网关','x-gateway':'网关标记','apim-request-id':'API 管理层','x-amzn-requestid':'AWS 链路线索'}
def profile(model,p):
    mid=model.lower().split('/')[-1]
    family=next((n for k,n in [('claude','Claude'),('gemini','Gemini'),('gpt','GPT'),('o1','GPT'),('o3','GPT'),('o4','GPT'),('deepseek','DeepSeek'),('qwen','Qwen')] if mid.startswith(k)),'通用')
    reasoning=mid.startswith(('o1','o3','o4','gemini-4','gpt-5','gpt-6','deepseek-r','claude-opus','claude-fable'))
    return dict(family=family,protocol=p,terminal=native.END[p],seconds=90 if reasoning else 30,output=2048 if reasoning else 1024,
                sampling='不做采样生效推断' if family=='Gemini' else '保留模型默认值',
                usage={'messages':'普通输入 + 缓存读写','gemini':'输入含缓存，输出另计思考','chat':'prompt_tokens / completion_tokens','responses':'input_tokens / output_tokens'}[p])

def question(index,seed):
    rng=random.Random(seed+index*997)
    a,b,c=rng.sample(range(13,89),3)
    ids=rng.sample(range(1000,9999),3)
    x,y,z=['Q'+str(i) for i in ids]
    vals=[rng.randint(1,20) for _ in range(9)]
    k=index%6
    hard=index>=6
    if k==0:
        text=f'每箱 {a} 件，入库 {b} 箱，随后退回供应商 {c} 件。'
        ans=a*b-c
        if hard:
            text+=f'再移出余量的三分之一（移出数量向下取整），最后补入 {a} 件。'
            ans+=a-ans//3
        text+='现有多少件？仅输出整数。'
    elif k==1:
        text=f'{x} 在 {y} 之前，{z} 在 {y} 之后。'
        if hard:
            text+=f'先交换首尾，再把第一项移到末尾。现在第一项是谁？'
        else:text+='中间是谁？'
        text+='只回复编号。'
        ans=y
    elif k==2:
        expr='sum(v*(i+1) for i,v in enumerate(xs[::-1]) if v%3!=0)' if hard else 'sum(xs[1::2])'
        text=f'Python 3: xs={vals}。表达式 {expr} 的结果是多少？仅输出整数。'
        ans=sum(v*(i+1) for i,v in enumerate(vals[::-1]) if v%3!=0) if hard else sum(vals[1::2])
    elif k==3:
        text=f'记录 {x} 已付 {a}，{y} 取消 {b}，{z} 已付 {c}。'
        if hard:text+=f'更正：{x} 改为取消，{y} 改为已付。'
        text+='仅输出 JSON 对象，字段 paid 为已付总额（整数），ids 为按原顺序排列的已付编号数组。'
        ans=dict(paid=(b if hard else a)+c,ids=[y if hard else x,z])
    elif k==4:
        text=f'Codes: {x}, {y}, {z}. '+('Sort in descending order and discard the middle item.' if hard else 'Keep the first two.')+' Return only the lowercase codes joined by one slash.'
        ans='/'.join(sorted([x,y,z],reverse=True)[::2] if hard else [x,y]).lower()
    else:
        lines=[f'节点{i}→R{rng.randrange(10000,99999)}' for i in range(150 if hard else 14)]
        lines[4]=f'节点4→{x}'
        lines.insert(len(lines)//2,f'{x}→{z}')
        text='每项为单向映射。'+('从节点4连续走两步' if hard else '从节点4走一步')+'，只输出目的编号。\n'+'；'.join(lines)
        ans=z if hard else x
    return text,ans if isinstance(ans,dict) else str(ans)

def probe_task(i,seed):
    text,ans=question(i,seed)
    return dict(spec=dict(marker=ans),steps=[dict(name='send',messages=[dict(role='user',content=text)])])

def direct(root):
    host=urlsplit(root).hostname
    if root=='https://aiplatform.googleapis.com':return 'Google Cloud'
    if root=='https://api.deepseek.com':return 'DeepSeek API'
    if root in ('https://dashscope.aliyuncs.com','https://dashscope-intl.aliyuncs.com'):return '阿里云百炼'
    if root=='https://'+str(host) and host in PROVIDERS:return PROVIDERS[host]
    if not root.startswith('https://') or not host:return None
    for suffix,label in [('.openai.azure.com','Azure OpenAI'),('.aiplatform.googleapis.com','Google Cloud'),('-aiplatform.googleapis.com','Google Cloud')]:
        if host.endswith(suffix):return label
    if host.startswith('bedrock-runtime.') and host.endswith('.amazonaws.com'):return 'AWS Bedrock'
    return None

def configure(d,url,prior):
    model=d['models'][0]
    rules=profile(model,d['protocol'])
    channel=hashlib.sha256(url.encode()).hexdigest()[:16]
    live=d['mode']=='真实调用'
    origin=direct(url) if live else None
    baseline=None
    for old in prior:
        if (not live or old.get('suite')!=SUITE or old.get('mode')!='真实调用' or old.get('state')!='已完成'
            or old.get('models')!=[model] or old.get('rules')!=rules or time.time()-old.get('epoch',0)>14*86400):continue
        own=old['channel']==channel
        official=old.get('origin') in ('OpenAI','Anthropic','Gemini Developer API')
        if not own and not official:continue
        if old.get('origin') and old['origin']!=PROVIDERS.get(urlsplit(native.ROOT[d['protocol']]).hostname):continue
        answers=ability_rows(old)
        if len(answers)!=12 or not all(valid(r) for r in answers):continue
        if baseline and not official:continue
        baseline=dict(id=old['id'],date=old['date'],source='原厂直连样本' if official else '同渠道历史',
                      seed=old['suiteSeed'],passed=[r['result']=='通过' for r in answers])
        if official:break
    if d['mode']=='降智模拟':baseline=dict(source='受控参考',id='fixture',seed=1234,passed=[True]*12)
    d.update(policy=VERSION,version='oneclick-4',suite=SUITE,rules=rules,epoch=time.time(),channel=channel,origin=origin,
             suiteSeed=baseline['seed'] if baseline else random.SystemRandom().getrandbits(48),baseline=baseline)
    d['plan']+= [dict(task_type='ability',index=i,steps=1,title=NAMES[i%6]+(' · 进阶' if i>=6 else ' · 基础')) for i in range(12)]
    d['limit']+=12
    aux=secondary.DATA.get((d['protocol'],model))
    if aux and d['check']!='enroll':
        d['secondary']=dict(source='relaycheck v2',date=aux['date'])
        d['plan']+=[dict(task_type='auxiliary',index=i,steps=1,title='独立指纹 · '+q['id']) for i,q in enumerate(aux['questions'])]

def ability_rows(d):return [r for r in d['rows'] if r.get('task')=='ability']
def valid(r):return r['result'] in ('通过','内容不符','字段不符','JSON 无效') and r['status']==200

def evidence(d):
    rows=d['rows']
    abilities=ability_rows(d)
    usable=[r for r in abilities if valid(r)]
    correct=sum(r['result']=='通过' for r in usable)
    baseline=d['baseline']
    loss=gain=0
    if baseline:
        for r in usable:
            before=baseline['passed'][r['index']]
            after=r['result']=='通过'
            loss+=before and not after
            gain+=after and not before
    down=bool(baseline and len(usable)==12 and loss-gain>=3)
    quality=('疑似能力下降，需复验' if down else '样本不足，无法判断变化' if len(usable)<12 else
            '未发现明显下降' if baseline else '无同条件基线，仅展示本次表现')
    notes=Counter(h for r in rows if r.get('status')==200 for h in r.get('signals',[]))
    ids={r.get('version_hash') or r.get('returned_hash') for r in rows if r.get('status')==200}-{None}
    aliases=sum(r.get('model_match') is False or r.get('model_signal')=='返回名不同' for r in rows)
    via=d['origin']
    source=('模拟环境' if d['mode']!='真实调用' else '未获得成功响应' if not any(r.get('status')==200 for r in rows)
            else via+' 入口' if via else '中转入口 · '+('、'.join(notes) if notes else '上游待核'))
    proof=d.get('proof',{})
    call=proof.get('call','abstain')
    provisional=d.get('validationVersion') and d.get('mode')=='真实调用' and d['check']=='dual' and not proof.get('calibrated')
    if provisional:call='abstain'
    dual=d['check']=='dual'
    identity={'consistent':'与参考行为一致','different':'行为偏离参考','mixed':'出现两类参考特征'}.get(call,'证据不足')
    if provisional:identity='双参考未校准，暂不判定'
    if d['check'] in ('numeric','repeat','initial'):identity=proof.get('verdict','样本不足')
    if d['check']=='enroll':identity='已采集原厂参考' if d.get('enrolled') else '参考采集不完整'
    route=('疑似混合路由' if call=='mixed' else '返回版本变化，需复核' if len(ids)>1 else
           '本批未检出混合' if dual and call=='consistent' else '缺少可判双参考')
    aux=[r for r in rows if r.get('task')=='auxiliary' and valid(r)]
    agreement=sum(r['result']=='通过' for r in aux)
    if call=='abstain' and not provisional and len(aux)==6:identity='辅助指纹相符度 '+str(agreement)+'/6，待核'
    return dict(auxCount=len(aux),auxMatch=agreement,identity=identity,route=route,source=source,signals=dict(notes),versionCount=len(ids),aliases=aliases,
                warning='入口与响应标记仅为线索，授权与账号池未核实',quality=quality,correct=correct,valid=len(usable),
                loss=loss,gain=gain,down=down,call=call,reference=baseline and baseline['source'],
                abilitySeq=[r['seq'] for r in usable],proofSeq=[r['seq'] for r in rows if r['kind']=='验真'])

def grade(d):
    ev=evidence(d)
    core=[r for r in d['rows'] if r.get('task')!='ability' and r['kind']=='生成']
    rows=d['rows']
    parts=[]
    def add(name,weight,ratio,desc):
        parts.append(dict(name=name,max=weight,included=ratio is not None,value=round(weight*(ratio or 0),2),desc=desc))
    call=ev['call']
    known=call in ('consistent','mixed','different')
    # Single-source results contribute identity evidence only. A dual probe is scored once.
    add('验真与掺水',35 if d['check']=='dual' else 20,int(call=='consistent') if known else None,ev['identity']+' · '+ev['route'])
    add('模型能力',25,ev['correct']/ev['valid'] if ev['valid']>=9 else None,f"{ev['correct']} / {ev['valid']} 有效题 · "+ev['quality'])
    tool=d.get('acceptance',{}).get('tool','必测')
    if tool!='必测':core=[r for r in core if r.get('task')!='tool_roundtrip']
    total=6 if tool=='必测' else 4
    passed=[r for r in core if r['result']=='通过']
    fast=sum(r['ms']!=None and r['ms']<=1000*d['rules']['seconds'] for r in passed)
    add('业务交付',20,(len(passed)*.8+fast*.2)/total,f'{len(passed)} / {total} 步通过，{fast} 步按时')
    clean=basic=0
    assessed=[r for r in rows if r['kind'] in ('生成','验真')]
    if d.get('acceptance'):
        assessed=[r for r in rows if r['kind'] in ('生成','验真','专项') and r.get('status')==200 and not r.get('code','').endswith('Check')]
    for r in assessed:
        u=ledger.meter(r['usage'],d['protocol'])
        if not u['invalid'] and None not in (u['input'],u['output']):
            basic+=1
            clean+=not u['notes']
    add('Token 计量',10,(7*basic+3*clean)/(10*max(len(assessed),1)),f'{clean} / {len(assessed)} 条完整一致')
    bill=(d.get('settlements') or [{}])[-1].get('status','缺少结算流水')
    add('扣费核对',10,int(bill=='一致') if bill in ('一致','有差额') else None,bill)
    cover=sum(i['max'] for i in parts if i['included'])
    raw=math.floor(100*sum(i['value'] for i in parts)/cover+.5)
    caps=[]
    if call in ('different','mixed'):caps.append(ev['route'] if call=='mixed' else ev['identity'])
    conflict=ev['auxCount']==6 and ev['auxMatch']<3
    if ev['versionCount']>1 or d.get('proof',{}).get('versionChange'):caps.append('版本变化待复核')
    if ev['down'] and not d.get('depth'):caps.append(ev['quality'])
    if ev['valid']>=9 and ev['correct']/ev['valid']<.7:caps.append('固定题正确率低于 70%' if d.get('depth') else '能力正确率低于 70%')
    if len(passed)<(total if d.get('acceptance') else total-1):caps.append('基础交付不足')
    if not any(r.get('task')=='stream' for r in passed):caps.append('流式未完成')
    if tool=='必测' and not any(r['case']=='工具回执' for r in passed):caps.append('工具未闭环')
    if not basic:caps.append('无有效用量')
    if bill=='有差额':caps.append('账单差额待核')
    if d['state']=='安全暂停':caps.append('异常暂停')
    if ev['valid']<9:caps.append('能力交付不足')
    score=min(raw,79) if caps else raw
    label='不合格' if score<80 else '合格' if known and d['check']=='dual' else '基础合格'
    reasons=caps.copy()
    if d.get('depth') and ev['down']:reasons.append('单轮同题下降，待复验')
    if not known:reasons.append(ev['identity'] if d['check']=='enroll' else '身份未核实')
    if not d['check']=='dual':reasons.append(ev['route'])
    if conflict:
        reasons.insert(0,'辅助指纹分歧，需复验')
        if label=='合格':label='待复核'
    if ev['aliases']:
        reasons.append('核对模型别名')
        if label=='合格':label='待复核'
    if d['check']=='enroll':reasons=[ev['identity']]+[s for s in reasons if s!=ev['identity'] and s!=ev['route']]
    if not reasons:reasons.append('本轮未见关键异常')
    if 'standard' in d:
        origin=standards.provenance(d)
        meter=standards.meter_summary(d)
        ev.update(origin=origin,source=origin['label'],meter=meter)
        alerts=[]
        if len(origin['families'])>1 or origin['mismatch']:alerts.append('上游线索冲突')
        if meter['label'] in ('输入量未随长度增长','固定偏移，核对模板','偏移随长度变化，需复核','最近两次直采版本或计量不一致'):
            alerts.append(meter['label'])
        if d['check']=='numeric' and '偏离' in ev['identity']:alerts.append(ev['identity'])
        if d.get('check')=='repeat' and d.get('proof',{}).get('valid',0)>=30:
            if d['proof']['same']/d['proof']['valid']<.7:alerts.append('稳定题差异较大，待复采')
        if alerts:
            reasons=alerts+[r for r in reasons if r!='本轮未见关键异常']
            if score>=80:label='待复核'
    result=dict(version=VERSION,points=score,raw=raw,label=label,threshold=80,parts=parts,coverage=cover,caps=caps,reasons=reasons,evidence=ev)
    if d.get('specialVersion'):
        from . import special
        return special.apply(d,result)
    return result

