"""LogitPing 0.8.0 public bank. Separate from our paired calibration."""
import asyncio,json,os,shutil,subprocess,time
from pathlib import Path
from datetime import datetime
from urllib.parse import urlsplit
import httpx
from . import native,transport

ROOT=Path(__file__).resolve().parents[1]/'refs'/'logitping'
BANK=json.loads((ROOT/'catalog.json').read_text('utf8'))
FORMATS={'chat-completions':'chat','messages':'messages','responses':'responses'}
REFS={(FORMATS[v['apiFormat']],v['id']):v for v in BANK['refs']}

def match(p,model):
    ref=REFS.get((p,model))
    if ref:return ref
    return next((v for v in BANK['refs'] if v['route']==model and FORMATS[v['apiFormat']]==p),None)

def score(ref,text):
    node=shutil.which('node')
    if not node:raise ValueError('node required')
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP')}
    res=subprocess.run([node,'--permission','--allow-fs-read='+str(ROOT),str(ROOT/'check.cjs')],
        input=json.dumps(dict(claim=ref['id'],text=text)).encode(),capture_output=True,env=env,
        timeout=20,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    data=json.loads(res.stdout)
    call={'CONSISTENT':'consistent','INCONSISTENT':'different'}.get(data.get('verdict'),'abstain')
    if data['count']<512 or data['status']!='IDENTIFIED':call='abstain'
    elif call=='consistent' and data.get('match')!=ref['id']:call='abstain'
    return dict(data,call=call)

async def run(d,ref,url,key,event,save,consume):
    p=d['protocol']
    model=d['models'][0]
    d['phase']='社区指纹比对'
    d['proof']=dict(source='LogitPing 0.8.0',reference=ref['id'],provider=ref['provider'],date=ref['collectedAt'][:10],call='abstain')
    path,body=native.request(p,model,[dict(role='user',content=BANK['prompt'])])
    body.pop('max_completion_tokens',None)
    body[ref['tokenLimitField']]=ref['maxTokens']
    body['stream']=False
    from . import limits
    if not limits.permit(body):return
    r=dict(seq=len(d['rows'])+1,model=model,case='社区行为指纹',kind='验真',time=datetime.now().isoformat(),ms=None,ttft=None,usage={},status=None,result='发送中')
    d['rows'].append(r)
    save(d)
    start=time.monotonic()
    try:
        async with asyncio.timeout(180):
            await asyncio.to_thread(transport.check_destination,url,[urlsplit(url).hostname],allow_http=d.get('httpConfirmed',False))
            async with httpx.AsyncClient(timeout=150,trust_env=False) as client:
                async with client.stream('POST',url+path,json=body,headers=native.auth(p,key)) as resp:
                    out,obj=await consume(resp,p,r,start)
        if r['status']!=200:return
        r['result']='样本不足'
        if out.get('terminal_state')!=native.END[p] or out.get('error') or not out.get('content'):return
        result=await asyncio.to_thread(score,ref,out['content'])
        d['proof'].update(result)
        r['result']={'consistent':'参考相符','different':'参考偏离','abstain':'无法判断'}[result['call']]
    except (TimeoutError,httpx.TimeoutException):r['result']='验真超时'
    except Exception:r['result']='未完成比对'
    finally:r['ms']=round((time.monotonic()-start)*1000,1)

