import asyncio,json,re,secrets,sqlite3,time,hashlib
from datetime import datetime
from urllib.parse import urlsplit
import httpx,uvicorn
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse
from relaylab import expectations,validation,publishing,privatebank,performance,depth,workflow,ledger,acceptance,limits,delivery,enrollment,calibration,special,access,native,grade,automatic,engine,diagnosis,queueing
import os
from relaylab import config as c,history,tasks,planner,protocols
from relaylab.transport import check_destination
from relaylab.stats import latency_summary

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
token=secrets.token_hex(24)
db=sqlite3.connect(c.data_dir()/'desk.sqlite')
db.execute('create table if not exists reports(id text primary key,data text)')
active={}
def save(d):
    with db:
        db.execute('insert or replace into reports values(?,?)',(d['id'],json.dumps(d,allow_nan=False)))

def usage(u):
    u=u or {}
    keys='prompt_tokens input_tokens completion_tokens output_tokens total_tokens cached_tokens promptTokenCount candidatesTokenCount totalTokenCount cachedContentTokenCount thoughtsTokenCount toolUsePromptTokenCount reasoning_tokens cache_read_input_tokens cache_creation_input_tokens ephemeral_5m_input_tokens ephemeral_1h_input_tokens'.split()
    return {k:v for obj in (u,u.get('cache_creation') or {},u.get('input_tokens_details') or {},u.get('output_tokens_details') or {},u.get('prompt_tokens_details') or {},u.get('completion_tokens_details') or {}) for k,v in obj.items() if k in keys and type(v)==int}

def record(d,row):
    row['seq']=len(d['rows'])+1
    d['rows'].append(row)

def archive():
    for data, in db.execute('select data from reports').fetchall():
        d=json.loads(data)
        if d['state'] in ('运行中','排队中'):
            d['state']='异常中断，未重发'
            save(d)
    f=c.DEFAULT_HISTORY_SOURCE
    if not f.exists():return
    raw=f.read_bytes()
    key=hashlib.sha256(raw).hexdigest()
    if db.execute('select 1 from reports where id=?',(key,)).fetchone():return
    a=json.loads(raw.decode('utf-8-sig'))
    d=dict(id=key,name='Gemini 双模型专项验收',date=a[0]['time'][:16].replace('T',' '),mode='历史导入',protocol='chat',state='已完成',rows=[],version='history-1')
    labels=dict(timeout_no_status='响应前超时',timeout_after_2xx='响应后超时',http_5xx='服务端错误',http_4xx='请求错误',http_2xx_ok='通过')
    for x in a:
        n=history.normalize_record(x)
        record(d,dict(model=x.get('requested') or '目录',case=x.get('test') or x.get('path'),kind='生成' if n['is_generation'] else '探测',status=x.get('status'),ms=x.get('ms'),result=labels.get(n['terminal_state'],'探测' if not n['is_generation'] else '未完成'),usage=usage(x.get('usage')),time=x['time'],ttft=x.get('ttft_ms'),finish=x.get('finish_reason'),returned=x.get('model')))
    d['limit']=sum(r['kind']=='生成' for r in d['rows'])
    save(d)
archive()

login=access.deployed()

@app.middleware('http')
async def guard(req:Request,next):
    host=f'127.0.0.1:{c.PORT}'
    origin=os.environ.get('RELAYLAB_ORIGIN','http://'+host)
    if req.headers.get('host')!=host:return JSONResponse({},403)
    if req.url.path.startswith('/v1/'):
        grant=publishing.authorized(db,req)
        if not grant:res=JSONResponse({'detail':'需要有效令牌'},401,headers={'WWW-Authenticate':'Bearer'})
        elif req.headers.get('origin') not in (None,origin) or (req.method!='GET' and grant[1]!='run'):
            res=JSONResponse({'detail':'无调用权限'},403)
        else:
            req.state.grant=grant[0]
            res=await next(req)
    elif (req.method,req.url.path) in (('GET','/share'),('POST','/share/view')):
        res=await next(req)
        res.headers['X-Robots-Tag']='noindex, nofollow, noarchive'
    else:res=await login.handle(req) if login else None
    if res is None:
        if req.method!='GET' and (req.headers.get('origin')!=origin or req.headers.get('x-op')!=token):
            return JSONResponse({},403)
        res=await next(req)
    res.headers.update({'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})
    return res

@app.get('/favicon.ico')
async def icon():
    from fastapi.responses import Response
    return Response(status_code=204)

@app.get('/')
async def home():
    return HTMLResponse((c.APP_ROOT/'desk.html').read_text(encoding='utf-8-sig').replace('<!--AUDIT-->',(c.APP_ROOT/'audit.js').read_text(encoding='utf-8-sig')).replace('<!--LAB-->',(c.APP_ROOT/'lab.js').read_text(encoding='utf-8-sig')).replace('<!--ROUTES-->',(c.APP_ROOT/'routes.js').read_text(encoding='utf-8-sig')).replace('<!--SIMPLEJS-->',(c.APP_ROOT/'simple.js').read_text(encoding='utf-8-sig')).replace('<!--SIMPLECSS-->',(c.APP_ROOT/'simple.css').read_text(encoding='utf-8-sig')).replace('<!--ASSESS-->',(c.APP_ROOT/'assessment.js').read_text(encoding='utf-8-sig')+'\n'+(c.APP_ROOT/'performance.js').read_text(encoding='utf-8-sig')+'\n'+(c.APP_ROOT/'privatebank.js').read_text(encoding='utf-8-sig')+'\n'+(c.APP_ROOT/'publishing.js').read_text(encoding='utf-8-sig')+'\n'+(c.APP_ROOT/'validation.js').read_text(encoding='utf-8-sig')+'\n'+(c.APP_ROOT/'expectations.js').read_text(encoding='utf-8-sig')).replace('<!--ADMIN-->', '<button class="plain" onclick="signOut()">退出登录</button>' if login else '').replace('OP_TOKEN',token).replace('APP_PREFIX',os.environ.get('RELAYLAB_PREFIX','')))
@app.get('/reports')
async def reports():
    out=[json.loads(x[0]) for x in db.execute('select data from reports order by rowid desc')]
    series={w['report']:performance.series_summary(w) for raw, in db.execute("select data from watches where json_extract(data,'$.series')=1") for w in [json.loads(raw)]}
    for d in out:
        if d.get('expectedChannel'):d['channelVerdict']=expectations.compare(d)
        if d.get('perf'):
            d['performance']=performance.summarize(d)
            if d['id'] in series:d['series']=series[d['id']]
        if d['version']=='pair-1':d['pairStats']=pair.stats(d)
        rows=[r for r in d['rows'] if r['kind']=='生成']
        scoring=d
        if d.get('business'):
            d['businessResult']=privatebank.summary(d)
            scoring=dict(d,rows=[r for r in d['rows'] if r.get('task')!='business'])
        d['grade']=grade.score(scoring)
        if d.get('check'):d['grade']=grade.integrated(scoring,d['grade'])
        if d.get('acceptance') and not d.get('captureOnly'):
            d['requirements']=acceptance.summary(d)
            d['tokenAudit']=ledger.audit_usage(d)
        if d.get('captureOnly'):calibration.annotate(d)
        else:diagnosis.annotate(d)
        d['latency']=latency_summary([r['ms'] for r in rows if r['result']=='通过' and r['ms']!=None])
    delivery.annotate(out)
    performance.compare(out)
    return out

privatebank.register(app,db,active,reports)

@app.post('/stop')
async def stop():
    for event in active.values():event.set()
    return {}

def mock(p,answer,stream,tool,arg,broken):
    if p in ('messages','responses'):return native.fixture(p,answer,stream,tool,arg,broken)
    if p=='chat':
        m={'role':'assistant','content':answer}
        if tool:m.update(content=None,tool_calls=[dict(id='call1',type='function',function=dict(name='lookup_status',arguments=json.dumps(dict(order_id=arg))))])
        obj=dict(choices=[{'delta' if stream else 'message':m,'finish_reason':'tool_calls' if tool else 'stop'}])
    else:
        part={'functionCall':dict(name='lookup_status',args=dict(order_id=arg))} if tool else dict(text=answer)
        obj=dict(candidates=[dict(content=dict(role='model',parts=[part]),finishReason='STOP')])
    if stream:
        if broken and p=='gemini':del obj['candidates'][0]['finishReason']
        return httpx.Response(200,text='data: '+json.dumps(obj)+'\n\n'+('data: [DONE]\n\n' if p=='chat' and not broken else ''),headers={'content-type':'text/event-stream'})
    return httpx.Response(200,json=obj)

async def consume(resp,p,r,start):
    r['headerMs']=delivery.ms(start)
    r['status']=resp.status_code
    r['signals']=sorted({label for k,label in engine.SIGNALS.items() if k in resp.headers})
    if not resp.is_success:
        r['result']='HTTP '+str(resp.status_code)
        await diagnosis.error_info(resp,r)
        return {},{}
    stream='text/event-stream' in resp.headers.get('content-type','')
    lines=[]
    r['stream']=stream
    offset=0
    size=0
    obj={}
    adapter=protocols.ADAPTERS[p]
    async for line in resp.aiter_lines():
        size+=len(line)+1
        if size>2000000:raise ValueError()
        lines.append(line+'\n')
        if stream and not line:
            delivery.event(p,lines[offset:],r,delivery.ms(start))
            offset=len(lines)
    if stream:
        if offset<len(lines):delivery.event(p,lines[offset:],r,delivery.ms(start))
        delivery.finish(r)
        parsed=adapter.parse_stream(lines)
        r['events']=parsed.get('event_count')
        for ev in protocols.common.parse_sse_stream(lines):
            if ev['data'].strip()!='[DONE]':
                obj=json.loads(ev['data'])
                expectations.observe(r,obj)
                for part in (obj,obj.get('message') or {},obj.get('response') or {}):
                    r['usage'].update(usage(part.get('usage') or part.get('usageMetadata')))
    else:
        obj=json.loads(''.join(lines))
        parsed=adapter.parse_response(resp.status_code,obj)
        r['usage']=usage(obj.get('usage') or obj.get('usageMetadata'))
    if obj.get('error') or parsed.get('error'):
        r['diagnosis']=diagnosis.category(resp.status_code,str(obj.get('error') or parsed.get('error'))[:4096])
    expectations.observe(r,obj)
    engine.standards.observe(r,obj,resp.headers)
    r['stream']=stream
    return parsed,obj

def verify(p,r,out,obj,expected,tool,arg,stream,body):
    end=out.get('terminal_state')
    r['finish']=end if protocols.is_complete(p,end) else '无有效终态'
    if stream and r.get('stream') and not acceptance.sse(p,r):
        r.setdefault('wireIssue','流式起止或事件数量不符')
        return '协议未完成'
    if r.get('stream')!=stream or out.get('error') or (stream and p=='chat' and not out.get('done_seen')):
        return '协议未完成'
    if tool:
        if p in ('messages','responses'):return native.receipt(p,obj,arg,expected,body)
        if p=='chat':
            m=obj['choices'][0]['message']
            calls=m['tool_calls']
            call=calls[0]
            fn=call['function']
            if end!='tool_calls' or not call['id'] or json.loads(fn['arguments'])!={'order_id':arg}:return '工具参数错误'
            body['messages'] += [m,dict(role='tool',tool_call_id=call['id'],content='已受理，请仅回复回执码 '+expected)]
        else:
            m=obj['candidates'][0]['content']
            calls=[a['functionCall'] for a in m['parts'] if 'functionCall' in a]
            fn=calls[0]
            if end!='STOP' or fn['args']!={'order_id':arg}:return '工具参数错误'
            fr=dict(name='lookup_status',response=dict(receipt=expected,instruction='仅回复回执码'))
            if 'id' in fn:fr['id']=fn['id']
            body['contents'] += [m,{'role':'user','parts':[{'functionResponse':fr}]}]
        return '通过' if len(calls)==1 and fn['name']=='lookup_status' else '工具选择错误'
    if end!=native.END[p]:return '协议未完成'
    answer=(out.get('content') or '').strip()
    if isinstance(expected,dict):
        try:return '通过' if acceptance.same(acceptance.strict_json(answer),expected) else '字段不符'
        except ValueError:return 'JSON 无效'
    return '通过' if answer==expected else '内容不符'

async def run(d,url,key,event,base=None,stage=None):
    p=d['protocol']
    live=d['mode']=='真实调用'
    try:
        async with httpx.AsyncClient(timeout=45,trust_env=False) as client:
            if stage=='recovery':
                await performance.ladder(d,url,key,event,save,consume,client)
                return
            for model in d['models']:
                fails=0
                plan=d['plan'][:1] if stage=='probe' else d['plan'][1:] if stage=='rest' else d['plan']
                for t in plan:
                    kind=t['task_type']
                    seed=secrets.randbits(48)
                    if kind=='auxiliary':
                        d['phase']='独立指纹交叉检查'
                    if kind=='ability':
                        d['phase']='能力检测 · '+t['title']
                        seed=d['suiteSeed']
                        spec=engine.probe_task(t['index'],seed)
                    else:
                        spec=tasks.build_task_specs(kind,p,model,0,seed)
                    s=spec['spec']
                    step=spec['steps'][0]
                    stream=kind=='stream'
                    req=tasks.build_request(p,model,step,s,stream=stream)
                    body=req['body']
                    expected=s.get('fresh_value',s['marker'])
                    if kind=='json_schema':expected=dict(order_id=s['order_id'],amount=s['amount'],currency='CNY')
                    if p=='chat':body['max_tokens']=1024
                    elif p=='gemini':
                        body['generationConfig']={'maxOutputTokens':1024}
                        if kind=='json_schema':body['generationConfig']['responseMimeType']='application/json'
                        if 'tools' in body:body['tools']=[{'functionDeclarations':[body['tools'][0]['function']]}]
                    if d.get('rules'):
                        budget=d['rules']['output']
                        if p=='gemini':body['generationConfig']['maxOutputTokens']=budget
                        elif p=='responses':body['max_output_tokens']=budget
                        elif p=='chat' and d['rules']['family']=='GPT':
                            body.pop('max_tokens',None)
                            body['max_completion_tokens']=budget
                        else:body['max_tokens']=budget
                    if kind=='auxiliary':
                        req,q=engine.secondary.spec(model,p,t['index'])
                        body=req['body']
                        expected=q['answer']
                    if kind in ('meter','numeric'):
                        d['phase']='Token 计量对照' if kind=='meter' else '数字分布辅助复核'
                        req=engine.standards.request(d,kind,t['index'])
                        body=req['body']
                        expected='OK'
                    if kind=='special':
                        d['phase']=t['title']
                        req,expected,stream=special.build(d,t['code'])
                        body=req['body']
                    if kind=='depth':
                        d['phase']='深度能力 · '+t['title']
                        req,expected,digest=depth.build(d,t['index'])
                        body=req['body']
                    if kind=='business':
                        d['phase']='私有题库 · '+t['title']
                        business=privatebank.load(db,d['business']['id'])['cases'][t['index']]
                        req=privatebank.request(d,business)
                        body=req['body']
                    for idx in range(t['steps']):
                        if d['rows'] and live:
                            try:await asyncio.wait_for(event.wait(),3)
                            except TimeoutError:pass
                        if event.is_set():d['state']='已停止';return
                        if live and not limits.permit(body):d['state']='预算暂停';return
                        tool=kind=='tool_roundtrip' and idx==0
                        if tool:expected='R'+secrets.token_hex(4)
                        r=dict(kind='生成',model=model,case=t['title'] if not idx else '工具回执',seed=seed,status=None,ttft=None,ms=None,usage={},result='发送中',time=datetime.now().isoformat())
                        r.update(task=kind,index=t.get('index'),protocol=p,attempt=len(d['rows'])+1)
                        if kind=='business':r.update(kind='专项',rule=business['rule'])
                        chain=kind=='depth' and t['index']==17 and idx<2
                        if kind=='depth':
                            r.update(kind='专项',question_hash=digest,seed=d['depth']['seed'],step=idx)
                            if t['index']==17:r['case']=['并行查单','错误回执重查','合并有效数量'][idx]
                        if kind=='special':r.update(kind='专项',code=t['code'])
                        if kind in ('auxiliary','meter','numeric'):r['kind']='验真'
                        if kind=='ability':
                            r['seed']=seed+t['index']
                            r['question_hash']=hashlib.sha256(step['messages'][0]['content'].encode()).hexdigest()
                        record(d,r)
                        save(d)
                        start=time.monotonic()
                        try:
                            async with asyncio.timeout(90):
                                if live:
                                    await asyncio.to_thread(check_destination,url,[urlsplit(url).hostname],allow_http=d.get('httpConfirmed',False))
                                    headers=native.auth(p,key)
                                    async with client.stream('POST',url+req['path'],headers=headers,json=body) as resp:
                                        out,obj=await consume(resp,p,r,start)
                                else:
                                    await asyncio.sleep(.18)
                                    answer=json.dumps(expected) if isinstance(expected,dict) else expected
                                    if d['mode']=='降智模拟' and kind=='ability' and t['index']>=6:answer='?'
                                    resp=mock(p,answer,stream,tool,s.get('tool_arg_value'),d['mode']=='断流模拟')
                                    if kind=='depth' and d['mode']=='降智模拟' and t['index'] in (0,1,2,4,7,11,12):
                                        resp=mock(p,'9999',False,False,None,False)
                                    if chain:resp=httpx.Response(200,json=workflow.fixture(d,idx))
                                    out,obj=await consume(resp,p,r,start)
                                    if d.get('check') and not r['usage']:
                                        if p=='gemini':r['usage']=dict(promptTokenCount=40,candidatesTokenCount=5,totalTokenCount=45,cachedContentTokenCount=0)
                                        elif p=='messages':r['usage']=dict(input_tokens=40,output_tokens=5,cache_read_input_tokens=0,cache_creation_input_tokens=0)
                                        elif p=='responses':r['usage']=dict(input_tokens=40,output_tokens=5,total_tokens=45,cached_tokens=0)
                                        else:r['usage']=dict(prompt_tokens=40,completion_tokens=5,total_tokens=45,cached_tokens=0)
                                    if kind=='meter':
                                        count=(80,257,729)[t['index']]
                                        if p=='gemini':r['usage']=dict(promptTokenCount=count,candidatesTokenCount=1,totalTokenCount=count+1,cachedContentTokenCount=0)
                                        elif p=='messages':r['usage']=dict(input_tokens=count,output_tokens=1,cache_read_input_tokens=0,cache_creation_input_tokens=0)
                                        elif p=='responses':r['usage']=dict(input_tokens=count,output_tokens=1,cached_tokens=0,total_tokens=count+1)
                                        else:r['usage']=dict(prompt_tokens=count,completion_tokens=1,total_tokens=count+1,cached_tokens=0)
                                if live and isinstance(obj,dict):
                                    returned=obj.get('model') or obj.get('modelVersion') or (obj.get('response') or {}).get('model')
                                    if isinstance(returned,str) and returned:
                                        r['model_match']=returned==model
                                        r['version_hash']=hashlib.sha256(returned.encode()).hexdigest()[:16]
                                if r['status']==200 and not out.get('terminal_state') and not out.get('content'):
                                    r.setdefault('diagnosis','响应解析失败')
                                if r['status']==200 and r.get('diagnosis'):
                                    r['result']='接口错误'
                                elif r['status']==200 and kind=='business':
                                    r['result']=privatebank.check(d,r,business,out)
                                elif r['status']==200 and kind=='depth':
                                    if chain:
                                        r['result']=workflow.advance(d,r,obj,body,idx)
                                        if r['result'] not in ('通过','协议未完成'):r['assessed']=True
                                    else:r['result']=depth.mark(d,r,out,expected)
                                elif r['status']==200:
                                    if kind=='auxiliary':out['content']=engine.secondary.normalize(out.get('content') or '')
                                    r['result']=engine.standards.result(r,d,out) if kind in ('meter','numeric') else verify(p,r,out,obj,expected,tool,s.get('tool_arg_value'),stream,body)
                                    if kind=='special':r['result']=special.observe(r,d,out,obj,r['result'])
                                elif kind=='special' and special.boundary(r):r['result']='按预期拒绝'
                                elif r['result']=='发送中':r['result']='非预期状态'
                        except (TimeoutError,httpx.TimeoutException):
                            r.update(result='响应后超时' if r['status'] else '响应前超时',networkTimeout=True,diagnosis='请求超时')
                        except json.JSONDecodeError:
                            r.update(result='连接或解析失败',diagnosis='响应解析失败')
                        except Exception:
                            r.update(result='连接或解析失败',diagnosis='响应解析失败' if r['status'] else '连接失败')
                        r['ms']=round((time.monotonic()-start)*1000,1)
                        if r.get('code') in performance.SPEED:performance.speed(r,p)
                        save(d)
                        if stage=='probe':return
                        fails=fails+1 if not engine.valid(r) and r['result'] not in ('已采样','无有效数字') else 0
                        if kind=='depth' and r.get('assessed'):fails=0
                        if kind=='special' and r['status'] in (200,400,415,422) and not r.get('networkTimeout'):fails=0
                        if r.get('diagnosis') in diagnosis.BLOCK or fails>=3 or r['status'] in (401,403,429) or (r['status'] and 300<=r['status']<400):
                            d['state']='安全暂停';return
                        if r['result']!='通过':break
            if base and (d.get('captureOnly') or any(r['result']=='通过' for r in d['rows'])):
                await automatic.inspect_batch(d,base,url,key,event,save,consume)
            if d.get('perf',{}).get('ladder') and not event.is_set() and not d.get('probePaused') and not performance.blocked(d['rows']):
                await performance.ladder(d,url,key,event,save,consume,client,None if live else mock)
                d['perf']['blocked']=performance.blocked(d['rows'])
            d['state']='已停止' if event.is_set() else ('安全暂停' if d.get('probePaused') else '已完成')
    except Exception:d['state']='执行异常'
    finally:
        if not stage:active.pop(d['id'],None)
        save(d)

resolve_catalogue=automatic.register(app,db)

@app.post('/start')
async def start(req:Request):
    return await submit(await req.json())

async def submit(x):
    if active:raise HTTPException(409,'已有批次运行中')
    mode=x['mode']
    auto=x.get('auto') is True
    base=None
    if auto:
        if mode=='真实调用':
            if x.get('confirm') is not True:raise HTTPException(400,'请确认请求上限')
            profile=x.get('profile','auto')
            if not isinstance(profile,str) or profile not in acceptance.PROFILES:raise HTTPException(400,'验收要求无效')
            try:cfg=limits.parse(x.get('limits',{}))
            except (ValueError,TypeError,ArithmeticError):raise HTTPException(400,'请检查预算上限，金额预算需要填写正数输入和输出单价')
            url,selected=resolve_catalogue(dict(x,_queue=True))
            prior=[json.loads(row[0]) for row in db.execute("select data from reports where json_extract(data,'$.suite') is not null order by rowid desc")]
            if 'captureRounds' in x:
                try:group,jobs=calibration.prepare(selected,url,x['captureRounds'],enrollment.build(db) if x['captureRounds']==19 else None)
                except ValueError:raise HTTPException(400,'请使用 Google 官方 Gemini 型号。批量校准仅支持一个已有未校准双参考的型号')
            else:
                try:group,jobs,routes=performance.prepare(x,url,selected,prior,resolve_catalogue,profile,cfg)
                except (ValueError,TypeError,AttributeError,KeyError,ArithmeticError):raise HTTPException(400,'请核对 HTTPS 渠道、独立密钥、监控授权和报价。横评只能选择一个共同型号。')
            if 'captureRounds' not in x:
                expectations.apply(jobs,x.get('expectedChannels',{}))
                privatebank.attach(db,x,jobs,routes)
            for d,_ in reversed(jobs):save(d)
            event=active[group]=asyncio.Event()
            if 'captureRounds' in x:
                asyncio.create_task(queueing.process(group,jobs,url,x['key'].strip(),event,active,save,run))
            else:
                asyncio.create_task(limits.execute(queueing.process,group,jobs,routes,None,event,active,save,run,cfg,lambda:launch_series(jobs,routes,save)))
            return dict(id=jobs[0][0]['id'],group=group,ids=[d['id'] for d,_ in jobs])
        else:
            check=dict(kind='dual',limit=81+depth.STEPS+len(special.plan('chat','demo-model')))
            base=automatic.demo_base()
            x.update(protocol='chat',models='demo-model',url='')
        x['pack']='quick'
    p=x['protocol']
    models=list(dict.fromkeys(x['models'].split()))
    url=x['url'].rstrip('/')
    key=x['key'].strip()
    if not (p in native.ROOT and mode in ('真实调用','离线模拟','断流模拟','掺水模拟','降智模拟') and x['pack'] in ('trial','quick') and 1<=len(models)<=4 and all((auto or re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._-]{0,90}',m)) and not m.startswith('sk-') for m in models)):
        raise HTTPException(400,'请核对型号和任务配置')
    if mode=='真实调用' and (not key or (not auto and not re.fullmatch(r'https://[A-Za-z0-9.-]+(:[0-9]+)?',url)) or not x.get('confirm')):
        raise HTTPException(400,'需要 HTTPS 根地址、密钥和授权确认')
    pack=next(a for a in planner.list_packages() if a['key']==x['pack'])
    d=dict(id=secrets.token_hex(8),state='运行中',date=datetime.now().strftime('%Y-%m-%d %H:%M'),name=models[0]+' · '+pack['label'],mode=mode,models=models,protocol=p,rows=[],limit=len(models)*pack['requests_per_model_protocol'],plan=list(pack['tasks']),version='quick-1')
    if auto:
        d.update(httpConfirmed=url.startswith('http://'),check=check['kind'],budget=check['limit'],phase='服务与用量检查',name=models[0]+' · 综合测评')
        prior=(json.loads(row[0]) for row in db.execute('select data from reports order by rowid desc'))
        engine.configure(d,url,prior)
        engine.standards.plan(d,[])
        acceptance.configure(d,'auto',{})
        depth.setup(d,[])
        performance.configure(d,dict(ladder=True,hours=0),'模拟')
    save(d)
    event=active[d['id']]=asyncio.Event()
    asyncio.create_task(run(d,url,key,event,base))
    return {'id':d['id']}

validation.register(app,db,active,reports)
publishing.register(app,db,active,reports,resolve_catalogue.catalogue,submit,c.APP_ROOT)
from relaylab import audit_api,pair
audit_api.register(app,db,save,active,consume)
from relaylab import reference,watch
reference.register(app,db,active,consume)
launch_series=watch.register(app,db,active,consume,mock)
from relaylab import routing
routing.register(app,db,active,consume)

if __name__=='__main__':uvicorn.run(app,host=c.HOST,port=c.PORT,access_log=False)



