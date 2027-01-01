"""Only timing and counts survive parsing. No SSE payloads in evidence."""
import json, time
from . import acceptance,native,stats
from .protocols.common import parse_sse_stream

def ms(start):
    return round((time.monotonic()-start)*1000,2)

def event(p,lines,r,at):
    for ev in parse_sse_stream(lines):
        raw=ev['data'].strip()
        if not raw:continue
        r.setdefault('firstEventMs',at)
        r['eventFrames']=r.get('eventFrames',0)+1
        if r['eventFrames']>4096:raise ValueError('too many events')
        if raw=='[DONE]':
            acceptance.frame(p,r,{},True)
            if p=='chat':r['endMs']=at
            continue
        obj=json.loads(raw)
        acceptance.frame(p,r,obj)
        kind=obj.get('type')
        text=''
        thought=tool=end=False
        if p=='chat':
            ch=(obj.get('choices') or [{}])[0]
            delta=ch.get('delta') or {}
            text=delta.get('content') or ''
            thought=bool(delta.get('reasoning_content') or delta.get('reasoning'))
            tool=bool(delta.get('tool_calls'))
        elif p=='gemini':
            ch=(obj.get('candidates') or [{}])[0]
            parts=(ch.get('content') or {}).get('parts') or []
            text=''.join(x.get('text','') for x in parts if not x.get('thought'))
            thought=any(x.get('thought') and x.get('text') for x in parts)
            tool=any(x.get('functionCall') for x in parts)
            end=bool(ch.get('finishReason'))
        elif p=='messages':
            delta=obj.get('delta') or obj.get('content_block') or {}
            if delta.get('type') in ('text_delta','text'):text=delta.get('text','')
            thought=delta.get('type') in ('thinking_delta','thinking') and bool(delta.get('thinking'))
            tool=delta.get('type') in ('input_json_delta','tool_use')
            end=kind=='message_stop'
        elif p=='responses':
            if kind=='response.output_text.delta':text=obj.get('delta','')
            thought=kind in ('response.reasoning_summary_text.delta','response.reasoning_text.delta')
            tool=kind=='response.function_call_arguments.delta' or (obj.get('item') or {}).get('type')=='function_call'
            end=kind in ('response.completed','response.incomplete','response.failed')
        if end:r['endMs']=at
        if thought:r.setdefault('firstThoughtMs',at)
        if tool:r.setdefault('firstToolMs',at)
        if not isinstance(text,str) or not text or (not text.strip() and r.get('ttft') is None):continue
        if r.get('ttft') is None:r['ttft']=at
        else:r['maxGapMs']=round(max(r.get('maxGapMs',0),at-r['lastVisibleMs']),2)
        r['lastVisibleMs']=at
        r['contentEvents']=r.get('contentEvents',0)+1
        r['visibleChars']=r.get('visibleChars',0)+len(text)
        if r['contentEvents']==1:r['firstChars']=len(text)

def finish(r):
    if r.get('ttft') is None:return
    duration=r['lastVisibleMs']-r['ttft']
    if duration>=100:
        r['charsPerSecond']=round(1000*(r['visibleChars']-r['firstChars'])/duration,1)

def stream_request(p,model,msgs):
    path,body=native.request(p,model,msgs,True)
    if p=='chat':body.update(stream=True,stream_options=dict(include_usage=True))
    if p=='gemini':path=path.replace(':generateContent',':streamGenerateContent?alt=sse')
    return path,body

def metrics(rows,seconds):
    done=[r for r in rows if r.get('result')!='发送中']
    good=[r for r in done if r['result']=='通过']
    result=dict(total=len(done),passed=len(good),onTime=sum(r.get('ms') is not None and r['ms']<=seconds*1000 for r in good),
                noText=sum(r.get('status')==200 and r.get('ttft') is None for r in done),
                single=sum(r.get('contentEvents')==1 for r in good))
    for key in ('headerMs','firstEventMs','ttft','maxGapMs','ms','charsPerSecond','outputPerSec'):
        values=[r[key] for r in good if r.get(key)!=None]
        if values:
            roll=stats.latency_summary(values)
            result[key]=dict(n=len(values),median=roll['median'],p95=roll.get('p95'),maximum=max(values))
    return result

def breakdown(d):
    rows=[r for r in d['rows'] if r.get('result')!='发送中']
    def negative(r):return r.get('code') in ('tempCheck','thinkCheck','topCheck')
    checks=[r for r in rows if negative(r)]
    normal=[r for r in rows if not negative(r)]
    core=[r for r in normal if r.get('kind')=='生成']
    success=[r for r in normal if 200<=(r.get('status') or 0)<300]
    return dict(finished=len(rows),positive=len(normal),http=len(success),
                interrupted=sum('超时' in r['result'] or r['result'] in ('协议未完成','连接或解析失败','接口错误') for r in success),
                core=len(core),passed=sum(r['result']=='通过' for r in core),
                remaining=max(0,d.get('limit',len(core))-len(core)),
                rejected=sum(r['result']=='按预期拒绝' for r in checks),
                accepted=sum(r['result']=='越界仍返回答案' for r in checks),
                negative=len(checks),compat=sum(r.get('kind') in ('首次试连','兼容复测') for r in normal)+int(bool(d.get('switched'))),
                other400=sum(r.get('status')==400 for r in normal))

def annotate(reports):
    histories={}
    for d in reports:
        if not d.get('specialVersion') or d.get('captureOnly'):continue
        d['attemptStats']=breakdown(d)
        rows=[r for r in d['rows'] if r.get('code') in ('run1','run2','run3')]
        if rows:d['streamStats']=metrics(rows,d['rules']['seconds'])
        if not d.get('channel') or d['state']!='已完成' or d.get('mode')!='真实调用':continue
        key=(d['channel'],tuple(d['models']),d['protocol'],d['suite'],d['specialVersion'],d['rules']['seconds'],d.get('acceptance',{}).get('profile'))
        histories.setdefault(key,[]).append(d)
    for history in histories.values():
        history.sort(key=lambda x:x['epoch'],reverse=True)
        for cur,prev in zip(history,history[1:]):
            if cur['epoch']<=prev['epoch']:continue
            def checks(doc):
                return {(r['task'],r.get('index'),r['case']):r for r in doc['rows']
                        if r.get('kind')=='生成' and r.get('task') and r.get('result')!='发送中'
                        and (r['task']!='ability' or cur.get('suiteSeed')==prev.get('suiteSeed'))}
            left,right=checks(prev),checks(cur)
            diff=dict(id=prev['id'],date=prev['date'],compared=0,lost=[],gained=[],change={})
            for k,r in right.items():
                if k not in left:continue
                a=left[k]
                if k[0]=='ability' and (not r.get('question_hash') or a.get('question_hash')!=r['question_hash']):continue
                diff['compared']+=1
                if (a['result']=='通过')!=(r['result']=='通过'):
                    diff['lost' if a['result']=='通过' else 'gained'].append(dict(title=r['case'],before=a['seq'],after=r['seq']))
            for k in ('ttft','ms'):
                a,b=(x.get('streamStats',{}).get(k,{}) for x in (prev,cur))
                if min(a.get('n',0),b.get('n',0))>=2:diff['change'][k]=[a['median'],b['median']]
            if diff['compared']:cur['retest']=diff
