"""成对行为筛查。对照题不用于推断真实授权类型。"""
import asyncio,random,hashlib,secrets,time,json,re,math
from datetime import datetime
from urllib.parse import urlsplit
import httpx
from .transport import check_destination
from . import fingerprint,bank

from . import native
ROOT=native.ROOT
FAMILIES=['约束抽取','数值核对','顺序推理','多轮更正','结构转换']

def question(index,seed):
    rng=random.Random(seed)
    code=lambda:''.join(rng.choices('ABCDEFGHJKLMNPQRSTUVWXYZ23456789',k=7))
    a,b,c=code(),code(),code()
    n,m=rng.randrange(120,999),rng.randrange(12,90)
    rows=[
        ([f'只返回已发货订单号。{a} 待付，{b} 已发货，{c} 已退回。'],b),
        ([f'库存 {n}，发出 {m} 箱，每箱 1 件，退回 3 件。只输出剩余件数的阿拉伯数字。'],str(n-m+3)),
        ([f'{a} 先于 {b}，{c} 晚于 {b}。只输出居中的编号。'],b),
        ([f'将本批次代码记为 {a}。','收到。',f'更正为 {c}。只回复最新代码。'],c),
        ([f'仅返回 JSON 对象，唯一字段 id 的值为字符串 {a}。'],{'id':a})]
    return rows[index%5]

def stats(d):
    if d.get("profile")=="fingerprint":return fingerprint.analysis(d)
    pairs={}
    for r in d['rows']:pairs.setdefault(r['pair'],{})[r['side']]=r
    counts=dict(both=0,official=0,relay=0,neither=0,missing=0)
    evidence=[]
    for i in range(1,d['limit']//2+1):
        couple=pairs.get(i,{})
        a=couple.get('official',{})
        b=couple.get('relay',{})
        group='missing'
        if a.get('valid') and b.get('valid'):
            x,y=a['result']=='通过',b['result']=='通过'
            group='both' if x and y else 'official' if x else 'relay' if y else 'neither'
        counts[group]+=1
        evidence.append(dict(pair=i,group=group,official=a.get('seq'),relay=b.get('seq')))
    x,y=counts['official'],counts['relay']
    n=x+y
    p=min(1,2*sum(math.comb(n,i) for i in range(min(x,y)+1))/2**n)
    valid=len(evidence)-counts['missing']
    verdict='证据不足'
    if valid>=20 and not counts['missing'] and counts['both']+x>=valid*.8:
        verdict=('原厂优势，需独立复验' if x>y else '中转优势，需独立复验') if p<.05 else '未发现显著正确率差异'
    return dict(**counts,valid=valid,discordant=n,p=round(p,7) if valid else None,verdict=verdict,evidence=evidence)

def create(x):
    p=x['protocol']
    model=x['model'].strip()
    live=x.get('live') is True
    count=int(x['count'])
    if count not in (5,20) or p not in ROOT or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._-]{0,90}',model) or model.startswith('sk-'):
        raise ValueError('型号或对照规模不合法')
    profile=x.get('profile','correctness')
    if profile not in ('fingerprint','correctness') or profile=='fingerprint' and count!=20:raise ValueError()
    target=x.get('target','').rstrip('/')
    if live:
        if not re.fullmatch('https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?',target) or urlsplit(target).hostname in [urlsplit(k).hostname for k in ROOT.values()]:
            raise ValueError('请填写与原厂不同的 HTTPS 中转根地址')
        if not x.get('confirm') or not x.get('refkey') or not x.get('relaykey') or x['refkey'].strip()==x['relaykey'].strip():
            raise ValueError('请确认授权并使用两把独立限额凭据')
    return dict(id=secrets.token_hex(8),profile=profile,name=model+(' · 行为指纹' if profile=='fingerprint' else ' · 同题对照'),version='pair-1',mode='真实调用' if live else '差异模拟',protocol=p,
                date=datetime.now().strftime('%Y-%m-%d %H:%M'),state='运行中',limit=count*2,rows=[],models=[model],
                reference=ROOT[p] if live else '受控参考',channel=hashlib.sha256(target.encode()).hexdigest()[:12] if live else '受控差异')

async def execute(d,x,event,save,consume):
    p=d['protocol']
    live=d['mode']=='真实调用'
    model=d['models'][0]
    rng=random.SystemRandom()
    fails=0
    seen=set()
    async with httpx.AsyncClient(timeout=45,trust_env=False) as client:
        for i in range(d['limit'] if d.get('single') else d['limit']//2):
            fp=d.get('profile')=='fingerprint'
            for _ in range(100):
                seed=d['seeds'][i] if d.get('seeds') else secrets.randbits(48)
                if fp:
                    title,texts,choices=(bank if d.get('bank') else fingerprint).prompt(i,seed)
                    expected=None
                else:
                    title=FAMILIES[i%5]
                    texts,expected=question(i,seed)
                if tuple(texts) not in seen:break
            else:raise ValueError('无法生成唯一题目')
            seen.add(tuple(texts))
            msgs=[dict(role='assistant' if j%2 else 'user',content=t) for j,t in enumerate(texts)]
            path,body=native.request(p,model,msgs)
            for side in ([d['single']] if d.get('single') else rng.sample(['official','relay'],2)):
                ref=side=='official'
                if live and d['rows']:
                    try:await asyncio.wait_for(event.wait(),3)
                    except TimeoutError:pass
                if event.is_set():d['state']='已停止';return
                from . import limits
                if live and not limits.permit(body):d['state']='安全暂停';return
                r=dict(seq=len(d['rows'])+1,side=side,pair=i+1,case=title,kind='生成',seed=seed,model=model,valid=False,
                       time=datetime.now().isoformat(),status=None,result='发送中',usage={},ttft=None,ms=None,
                       input_hash=hashlib.sha256(json.dumps(body).encode()).hexdigest())
                d['rows'].append(r)
                save(d)
                start=time.monotonic()
                try:
                    async with asyncio.timeout(90):
                        if live:
                            url=ROOT[p] if ref else x['target'].rstrip('/')
                            key=x['refkey'] if ref else x['relaykey']
                            await asyncio.to_thread(check_destination,url,[urlsplit(url).hostname],allow_http=d.get('httpConfirmed',False))
                            head=native.auth(p,key)
                            async with client.stream('POST',url+path,headers=head,json=body) as resp:
                                out,obj=await consume(resp,p,r,start)
                        else:
                            await asyncio.sleep(.035)
                            text=(str(expected) if isinstance(expected,str) else json.dumps(expected)) if ref or i%2 else 'WRONG'
                            if fp:
                                if d.get('bank'):
                                    options=bank.item(i)[2]
                                else:options=fingerprint.PROBES[i%4][2]
                                keyidx=d.get('variant',0) if ref or d.get('same') else 1-d.get('variant',0)
                                if d.get('bank'):keyidx=d['mock_answers'][i]
                                text=chr(65+choices.index(options[keyidx]))
                            if p in ('messages','responses'):
                                obj=native.fixture(p,text,model=model).json()
                            elif p=='chat':
                                obj=dict(choices=[dict(message=dict(content=text),finish_reason='stop')],model=model,usage=dict(prompt_tokens=40,completion_tokens=5,total_tokens=45,prompt_tokens_details=dict(cached_tokens=0)))
                            else:
                                obj=dict(candidates=[dict(content=dict(parts=[dict(text=text)]),finishReason='STOP')],modelVersion=model,usageMetadata=dict(promptTokenCount=40,candidatesTokenCount=5,totalTokenCount=45,cachedContentTokenCount=0))
                            out,obj=await consume(httpx.Response(200,json=obj),p,r,start)
                        returned=obj.get('model') or obj.get('modelVersion') or ''
                        if returned and isinstance(returned,str):r['returned_hash']=hashlib.sha256(returned.encode()).hexdigest()[:16]
                        r['model_signal']='未报告' if not returned else '同名' if returned==model else '返回名不同'
                        r['valid']=out.get('terminal_state')==native.END[p] and bool(out.get('content')) and not out.get('error')
                        if r['valid']:
                            text=out['content'].strip()
                            if isinstance(expected,dict):
                                try:text=json.loads(text)
                                except ValueError:text=None
                            if fp:
                                r['valid']=text in ('A','B','C','D')
                                if r['valid']:r['choice']=choices[ord(text)-65]
                                r['result']='已采样' if r['valid'] else '格式不符'
                            else:r['result']='通过' if text==expected else '答案偏离'
                        elif r['result']=='发送中':r['result']='协议未完成'
                except (TimeoutError,httpx.TimeoutException):r['result']='响应后超时' if r['status'] else '响应前超时'
                except Exception:r['result']='连接或解析失败'
                r['ms']=round((time.monotonic()-start)*1000,1)
                save(d)
                fails=0 if r['valid'] else fails+1
                if fails>=3 or r['status'] in (401,403,429) or (r['status'] and 300<=r['status']<400):
                    d['state']='安全暂停'
                    return
    d['state']='已完成'

