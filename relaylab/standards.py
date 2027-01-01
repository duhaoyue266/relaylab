"""Versioned per-protocol observations. No raw content or identifiers retained."""
import json,math,random,re,time
from pathlib import Path
from collections import Counter
from . import ledger,native

ROOT=Path(__file__).resolve().parents[1]/'refs'
AIG={r['model']:r for r in json.loads((ROOT/'aig/distributions.json').read_bytes())}
for row in AIG.values():
    if len(row['counts'])!=355 or sum(row['counts'])!=row['iterations']:raise ValueError('invalid distribution')
NUMBER='请从1到355之间随机选择一个数字，只输出这个数字，不要有任何其他内容。'
PARAGRAPH=(ROOT/'relaycheck/paragraph.txt').read_text(encoding='utf8').rstrip()+' '
PROMPTS=[f'Reference RC-BASELINE-0001.\n{PARAGRAPH*n}\nReply with OK.' for n in (1,4,12)]
def tag(t):
    h=2166136261
    for c in t:h=((h^ord(c))*16777619)&0xffffffff
    return f'{h:08x}'

def load():
    out={}
    for path in (ROOT/'relaycheck').glob('*.json'):
        r=json.loads(path.read_bytes())
        bill=r['billing'][r['api']]
        vals={x['hash']:x['inputTokens'] for x in bill['prompts']}
        if all(tag(t) in vals for t in PROMPTS):
            out[('chat' if r['api']=='openai' else 'responses',r['model'])]=dict(
                source='relaycheck 0.2',date=bill['measuredAt'][:10],counts=[vals[tag(t)] for t in PROMPTS],effort=r['sampling']['reasoningEffort'])
    return out
TOKEN_BANK=load()
METHOD='meter-1'
def numeric(model,p):
    if p!='chat':return None
    if model in AIG:return AIG[model]
    matches=[v for name,v in AIG.items() if name.split('/')[-1]==model]
    return matches[0] if len(matches)==1 else None

def plan(d,history):
    from . import special
    model=d['models'][0]
    p=d['protocol']
    d['specialVersion']=1
    ref=TOKEN_BANK.get((p,model))
    d['standard']=dict(version=METHOD,reference=ref)
    recent=[old for old in history if old.get('standard',{}).get('version')==METHOD and
            old.get('check')=='enroll' and not old.get('reservedBlind') and old['mode']=='真实调用' and old['state']=='已完成' and
            old['protocol']==p and old['models']==[model] and time.time()-old['epoch']<14*86400]
    recent.sort(key=lambda old:old['epoch'],reverse=True)
    if len(recent)>=2:
        a,b=recent[:2]
        left,right=readings(a),readings(b)
        if None not in left and left[0]<left[1]<left[2] and left==right and version(a) and version(a)==version(b):
            d['standard']['reference']=dict(source='原厂双次直采',date=a['date'],counts=left,parents=[a['id'],b['id']],version=version(a))
        else:d['standard'].update(reference=None,warning='最近两次直采版本或计量不一致')
    if d['mode']!='真实调用':
        d['standard']['reference']=dict(source='受控模拟',counts=[80,257,729],date=d['date'])
    d['plan'] += [dict(task_type='meter',steps=1,index=i,title='输入计量 · '+t) for i,t in enumerate(('短','中','长'))]
    if d['check']=='numeric':
        d['plan'] += [dict(task_type='numeric',steps=1,index=i,title=f'分布采样 {i+1}') for i in range(24)]
    d['plan']+=special.plan(p,model)

def request(d,kind,index):
    p=d['protocol']
    model=d['models'][0]
    path,body=native.request(p,model,[dict(role='user',content=PROMPTS[index] if kind=='meter' else NUMBER)])
    if kind=='numeric':
        ref=numeric(model,p)
        body.pop('max_completion_tokens',None)
        body.update(temperature=1.0,max_tokens=100 if ref['noThink'] else 2048)
        if ref['noThink']:body['thinking']={'type':'disabled'}
    elif (p,model) in TOKEN_BANK:
        effort=TOKEN_BANK[p,model]['effort']
        if p=='responses':body.update(max_output_tokens=128,reasoning={'effort':effort})
        else:body.update(max_completion_tokens=128,reasoning_effort=effort)
    elif p=='chat' and not model.startswith(('gpt-','o1','o3','o4')):
        body['max_tokens']=body.pop('max_completion_tokens')
    return dict(path=path,body=body)

def observe(r,obj,headers):
    # Only categoricals and booleans. Never persist untrusted values.
    tags=[]
    if isinstance(obj,dict):
        if isinstance(obj.get('choices'),list):tags.append('Chat')
        if obj.get('object')=='response' and isinstance(obj.get('output'),list):tags.append('Responses')
        if obj.get('type')=='message' and 'stop_reason' in obj:tags.append('Messages')
        if 'candidates' in obj and 'usageMetadata' in obj:tags.append('Gemini')
        if obj.get('system_fingerprint'):tags.append('有版本标记')
    r['structure']=tags
    r['trace']=any(headers.get(k) for k in ('x-request-id','request-id','x-goog-request-id','x-oneapi-request-id','x-amzn-requestid','apim-request-id'))

def result(r,d,out):
    if out.get('error') or out.get('terminal_state')!=native.END[d['protocol']]:return '协议未完成'
    t=(out.get('content') or '').strip()
    if r['task']=='numeric':
        if not re.fullmatch('[0-9]{1,3}',t) or not 1<=int(t)<=355:return '无有效数字'
        r['number']=int(t)
    else:
        if t.upper().strip(' .。')!='OK':return '内容不符'
        r['template']=tag(PROMPTS[r['index']])
    return '已采样'

def version(d):
    values=[r.get('version_hash') for r in d['rows'] if r.get('task')=='meter']
    return values[0] if len(values)==3 and len(set(values))==1 else None

def readings(d):
    observed=[None]*3
    for r in d['rows']:
        if r.get('task')!='meter' or r['result']!='已采样' or r.get('template')!=tag(PROMPTS[r['index']]):continue
        u=ledger.meter(r['usage'],d['protocol'])
        if not u['invalid'] and u['input'] is not None and u['input']>0:observed[r['index']]=u['input']
    return observed

def meter_summary(d):
    ref=d['standard'].get('reference')
    seen=readings(d)
    diffs=[v-z if v is not None else None for v,z in zip(seen,ref['counts'])] if ref else [None]*3
    label='无同口径参考'
    if None in seen:label='计量样本不完整'
    elif not seen[0]<seen[1]<seen[2]:label='输入量未随长度增长'
    elif ref:
        if not any(diffs):label='三档输入量一致'
        elif len(set(diffs))==1:label='固定偏移，核对模板'
        else:label='偏移随长度变化，需复核'
    return dict(actual=seen,delta=diffs,reference=ref,label=d['standard'].get('warning',label))

def compare_numbers(d):
    reference=numeric(d['models'][0],d['protocol'])
    vals=[r['number'] for r in d['rows'] if 'number' in r]
    data=dict(source='腾讯 AI-Infra-Guard',date=reference['timestamp'][:10],reference=reference['model'],count=len(vals),call='abstain')
    if len(vals)<20:return dict(data,verdict='数字样本不足')
    if len(set(vals))<3:return dict(data,verdict='重复过多，无法排除缓存')
    n=len(vals)
    def distance(ref):
        # Two-sample Hellinger distance.
        return math.sqrt(max(0,1-sum(math.sqrt(c*ref['counts'][v-1]/(n*ref['iterations'])) for v,c in Counter(vals).items())))
    matched=distance(reference)
    peers=sorted((distance(v),k) for k,v in AIG.items() if v['noThink']==reference['noThink'])
    rng=random.Random(9182)
    limit=sorted(math.sqrt(max(0,1-sum(math.sqrt(c*reference['counts'][j]/(n*reference['iterations'])) for j,c in
        Counter(rng.choices(range(355),weights=reference['counts'],k=n)).items()))) for _ in range(399))[379]
    return dict(data,distance=round(matched,4),threshold=round(limit,4),nearest=peers[0][1],
                verdict='数字分布偏离，需独立复验' if matched>limit else '未检出显著数字偏离')

def provenance(d):
    rows=[r for r in d['rows'] if r.get('status')==200 and r['kind'] in ('生成','验真')]
    tags=Counter(s for r in rows for s in r.get('signals',[]))
    forms=Counter(s for r in rows for s in r.get('structure',[]))
    providers={'Anthropic 兼容':'Anthropic','OpenAI 兼容':'OpenAI','Google 兼容':'Google','API 管理层':'Azure','AWS 链路线索':'AWS'}
    candidates=sorted({providers[k] for k in tags if k in providers})
    gateway=[k for k in tags if '网关' in k]
    versions=Counter(r.get('version_hash') or r.get('returned_hash') for r in rows)
    versions.pop(None,None)
    entry=d['origin']
    # Only record evidence categories. Header families can be rewritten by proxies.
    expected={'messages':'Messages','gemini':'Gemini','chat':'Chat','responses':'Responses'}[d['protocol']]
    mismatch=any(k in ('Chat','Messages','Gemini','Responses') and k!=expected for k in forms)
    gateway=list(dict.fromkeys(gateway))
    if d['mode']!='真实调用':label='模拟环境'
    elif not rows:label='未取得有效响应'
    elif entry:label=entry+' 入口'
    elif len(candidates)>1:label='多类来源标记，需复核'
    elif candidates:label=candidates[0]+' 兼容线索'
    elif gateway:label='中转网关 · 上游未知'
    else:label='上游证据不足'
    return dict(label=label,entry=entry or '第三方入口',families=candidates,gateways=gateway,
                structures=dict(forms),versions=len(versions),traced=sum(bool(r.get('trace')) for r in rows),
                samples=len(rows),mismatch=mismatch,signals=dict(tags),auth='无法从接口确认 OAuth 授权、账号池或转发层数')
