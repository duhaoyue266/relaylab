"""Bounded one-click probes. Persist observations, never requests or reasoning text."""
import base64,hashlib,io,math,random,statistics,struct,wave,zlib
from pathlib import Path
from . import acceptance,native,ledger

GROUPS=[
 ('参数约束',5,'cap,control,stop,sampling,tempCheck,topCheck,thinkCheck'),
 ('前缀缓存',5,'cold,hot,other,again'),
 ('推理能力',6,'low,high'),
 ('上下文召回',5,'short,medium,long'),
 ('多模态',4,'image,pdf,audio,video'),
 ('流式稳定性',5,'run1,run2,run3')]
LABELS='输出截断 默认对照 停止词 采样参数 温度边界 topP边界 推理档位边界 首次A 重用A 新前缀B 回访A 低档 高档 短对照 中篇 长篇 图片 文档 音频 视频 采样1 采样2 采样3'.split()
CODES=[c for _,_,cs in GROUPS for c in cs.split(',')]
SAMPLING={f'{key}{side}{n}':(key,v) for key,levels in [('temperature',(.1,.9)),('topP',(.1,.95))]
          for side,v in zip(('Low','High'),levels) for n in range(3)}
def plan(p,model):
    skip=set()
    if p=='responses':skip.add('stop')
    if p=='messages':skip.add('thinkCheck')
    if p!='gemini':skip.add('video')
    if p!='gemini' and not (p=='chat' and 'audio' in model.lower()):skip.add('audio')
    if p=='chat':skip.add('pdf')
    return [dict(task_type='special',steps=1,code=c,title=name+' · '+LABELS[CODES.index(c)])
            for name,_,cs in GROUPS for c in cs.split(',') if c not in skip]+[
            dict(task_type='special',steps=1,code=c,title='参数对照 · '+c) for c in ['cap64','nested',*SAMPLING]]

def media(c,rng):
    i=rng.randrange(2)
    if c=='video':
        return 'video/mp4',Path(__file__).with_name(f'pulse{i}.mp4').read_bytes(),'First screen color? Reply only RED or BLUE.',('BLUE','RED')[i]
    if c=='audio':
        buf=io.BytesIO()
        with wave.open(buf,'wb') as f:
            f.setparams((1,2,16000,0,'NONE','NONE'))
            for freq in [330,990][::1-2*i]:
                f.writeframes(b''.join(struct.pack('<h',int(12000*math.sin(math.tau*freq*t/16000))) for t in range(16000)))
        return 'audio/wav',buf.getvalue(),'Does pitch rise or fall? Reply UP or DOWN only.',('UP','DOWN')[i]
    if c=='pdf':
        code=str(rng.randrange(100000,999999))
        data=b'%PDF-1.4\n'
        offsets=[]
        stream=b'BT /F 30 Tf 50 100 Td ('+code.encode()+b') Tj ET'
        for obj in [b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
                    b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>',
                    b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
                    b'<< /Length %d >>\nstream\n'%len(stream)+stream+b'\nendstream']:
            offsets.append(len(data))
            data+=b'%d 0 obj\n'%len(offsets)+obj+b'\nendobj\n'
        data+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(b'%010d 00000 n \n'%n for n in offsets)+b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n'%len(data)
        return 'application/pdf',data,'Return only the six digits in the file.',code
    def chunk(tag,b):
        return struct.pack('>I',len(b))+tag+b+struct.pack('>I',zlib.crc32(tag+b))
    colors=list('RGBY')
    rng.shuffle(colors)
    pixels=dict(R=b'\xff\0\0',G=b'\0\xff\0',B=b'\0\0\xff',Y=b'\xff\xff\0')
    raw=b''.join((b'\0'+pixels[colors[j]]*96+pixels[colors[j+1]]*96)*96 for j in (0,2))
    data=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',192,192,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    return 'image/png',data,'Read grid in row order. Return four letters only (R red G green B blue Y yellow).',''.join(colors)

def build(d,c):
    if c=='nested':return acceptance.nested(d)
    p,m=d['protocol'],d['models'][0]
    rng=random.Random(d['group'] if d.get('perf',{}).get('paired') else d['id'])
    stream=c.startswith('run')
    expected='OK'
    prompt='Return OK only.'
    cache=c in ('cold','hot','other','again')
    if cache:
        prefix=hashlib.sha256((d['id']+('B' if c=='other' else 'A')).encode()).hexdigest()
        prompt=prefix+(' orange' if c=='other' else ' apple')*4608+'\n'+prompt
    if c in SAMPLING:
        prompt='任选下列一个字母来代表清晨，不解释。只输出 A、B、C 或 D。'
        expected='A'
    if c in ('control','cap','cap64','stop'):
        expected=' '.join(map(str,range(1,101)))
        prompt='Print integers 1 through 100 separated by single spaces only.'
    if c in ('low','high'):
        a,b,k=rng.sample(range(11,40),3)
        prompt=f'Start x={a}. Repeat 5 times: x=(x*{b}+{k}) mod 97. Return only final decimal integer.'
        for _ in range(5):a=(a*b+k)%97
        expected=str(a)
    if c in ('short','medium','long'):
        keys=[str(rng.randrange(100000,999999)) for _ in range(3)]
        expected=' '.join(keys)
        n=dict(short=16,medium=4096,long=16384)[c]
        pad=' '.join(rng.choices('river hill east paper book pen leaf stone cloud green'.split(),k=n))
        prompt=f'Alpha={keys[0]} {pad} Beta={keys[1]} {pad} Gamma={keys[2]}\nReturn Alpha Beta Gamma values in order, spaces only.'
    if stream and d.get('perf'):
        from . import performance
        path,body,ans=performance.build(p,m,d['id'][:8]+c)
        return dict(path=path,body=body),ans,True
    if stream:
        expected=' '.join(str(x) for x in range(1,21))
        prompt='List 1 through 20, separated by spaces only.'
    attach=c in ('image','audio','video','pdf')
    if attach:
        mime,data,prompt,expected=media(c,rng)
        encoded=base64.b64encode(data).decode()
        uri='data:'+mime+';base64,'+encoded
    msg=dict(role='user',content=prompt)
    path,b=native.request(p,m,[msg],stream)
    cfg=b.get('generationConfig',b)
    key=dict(chat='max_completion_tokens',gemini='maxOutputTokens',messages='max_tokens',responses='max_output_tokens')[p]
    if p=='chat' and d['rules']['family']!='GPT':
        cfg.pop(key)
        key='max_tokens'
    cfg[key]=32 if c=='cap' else 2048 if c in ('low','high') else 1024
    if c=='cap64':cfg[key]=64
    if c in SAMPLING:
        param,value=SAMPLING[c]
        cfg['top_p' if param=='topP' and p!='gemini' else param]=value
        cfg[key]=128
    if c=='stop':
        expected=' '.join(map(str,range(1,11)))
        cfg[{'chat':'stop','messages':'stop_sequences','gemini':'stopSequences'}[p]]=[' 11']
    if c in ('tempCheck','topCheck','thinkCheck'):
        cfg[key]=64
        if c=='tempCheck':cfg['temperature']=-1
        elif c=='topCheck':cfg['topP' if p=='gemini' else 'top_p']=1.5
        elif p=='gemini':cfg['thinkingConfig']=dict(thinkingLevel='INVALID')
        elif p=='responses':cfg['reasoning']=dict(effort='invalid')
        else:cfg['reasoning_effort']='invalid'
    if c=='sampling':
        cfg['topP' if p=='gemini' else 'top_p']=.6
    if stream and p=='chat':b.update(stream=True,stream_options={'include_usage':True})
    if stream and p=='gemini':path=path.replace(':generateContent',':streamGenerateContent?alt=sse')
    if cache and p=='messages':msg['content']=[dict(type='text',text=prompt,cache_control={'type':'ephemeral'})]
    if c in ('low','high'):
        if p=='gemini':
            cfg['thinkingConfig']=dict(thinkingBudget=128 if c=='low' else 1536) if '2.5' in m else dict(thinkingLevel=c.upper())
        elif p=='messages':
            if '4-6' in m or '4-7' in m or 'opus-5' in m:
                b.update(thinking=dict(type='adaptive'),output_config=dict(effort=c))
            else:b['thinking']=dict(type='disabled') if c=='low' else dict(type='enabled',budget_tokens=1536)
        elif p=='responses':b['reasoning']=dict(effort=c)
        else:b['reasoning_effort']=c
    if attach:
        if p=='gemini':b['contents'][0]['parts'].insert(0,dict(inlineData=dict(mimeType=mime,data=encoded)))
        elif p=='messages':msg['content']=[dict(type='document' if c=='pdf' else 'image',source=dict(type='base64',media_type=mime,data=encoded)),dict(type='text',text=prompt)]
        elif p=='responses':msg['content']=[dict(type='input_file',filename='sample.pdf',file_data=uri) if c=='pdf' else dict(type='input_image',image_url=uri),dict(type='input_text',text=prompt)]
        else:msg['content']=[dict(type='input_audio',input_audio=dict(data=encoded,format='wav')) if c=='audio' else dict(type='image_url',image_url=dict(url=uri)),dict(type='text',text=prompt)]
    return dict(path=path,body=b),expected,stream


def boundary(r):
    names={'tempCheck':{'temperature'},'topCheck':{'topP','top_p'},'thinkCheck':{'thinkingLevel','thinking_level','reasoning_effort','reasoning.effort'}}
    return (r['status'] in (400,422) and r.get('diagnosis')=='参数校验失败' and
            bool(names.get(r['code'],set()).intersection(r.get('parameters',[]))) and
            'unsupported_parameter' not in r.get('errorCodes',[]) and r.get('rangeError'))

def observe(r,d,out,obj,normal):
    c=r['code']
    u=r['usage']
    met=ledger.meter(u,d['protocol'])
    r.update(inputCount=met['input'],cacheRead=met['cache'],generated=met['output'],
             reasoningCount=u.get('thoughtsTokenCount',u.get('reasoning_tokens')),
             thinkingSeen=any(isinstance(x,dict) and x.get('type') in ('thinking','redacted_thinking','reasoning') for x in (obj.get('content') or obj.get('output') or []) if isinstance(x,dict)))
    if d['mode']!='真实调用':
        if c.startswith('run'):r.update(contentEvents=3,maxGapMs=50)
        r.update(inputCount=dict(short=50,medium=8200,long=32800).get(c,4610),cacheRead=4500 if c in ('hot','again') else 0)
        if c in ('cap','cap64'):r.update(generated=32 if c=='cap' else 64,finish='模拟截断');return '通过'
        if c in ('low','high'):r['reasoningCount']=16 if c=='low' else 120
    if c in SAMPLING and normal in ('通过','内容不符'):
        text=(out.get('content') or '').strip()
        if text not in ('A','B','C','D'):return '格式不符'
        r['option']=text
        return '已采样'
    if c in ('cap','cap64'):
        ceiling=32 if c=='cap' else 64
        if r['generated'] is None:return '计量不足'
        if r['generated']>ceiling:return '超出输出上限'
        reason=out.get('finish_reason') or out.get('terminal_state')
        if reason in ('length','max_tokens','max_output_tokens','MAX_TOKENS') and 0<r['generated']<=ceiling and not r.get('stream'):
            r['finish']=reason
            return '通过'
        return '未观察到截断'
    if c=='stop' and d['protocol']=='messages' and out.get('terminal_state')=='stop_sequence':
        return '通过' if (out.get('content') or '').strip()=='1 2 3 4 5 6 7 8 9 10' and obj.get('stop_sequence')==' 11' else '内容不符'
    if c in ('short','medium','long') and normal=='通过':
        if not r['inputCount']:return '输入量未报告'
        if r['inputCount']<dict(short=1,medium=7000,long=28000)[c]:return '回报长度不足'
    if c.endswith('Check') and normal=='通过':
        return '越界仍返回答案' if d['mode']=='真实调用' else '按预期拒绝'
    if c=='sampling' and normal=='通过':return '已接受，效果未验证'
    return normal

def apply(d,g):
    rows={r['code']:r for r in d['rows'] if r.get('task')=='special'}
    parts=g['parts']
    for part,weight in zip(parts,[30 if d['check']=='dual' else 18,12,15,8,5]):
        part.update(value=round(weight*part['value']/part['max'],2),max=weight)
    meter=g['evidence'].get('meter',{})
    if not meter.get('reference') or None in meter.get('delta',[]) or any(meter.get('delta',[])):
        parts[3].update(value=round(parts[3]['value']/2,2),max=4)
        parts[3]['desc']+=' · 仅计字段质量'
    caps=g['caps']
    policy=d.get('acceptance')
    if policy:
        audit=ledger.audit_usage(d)
        if audit['total']:
            parts[3]['value']=round(min(parts[3]['value'],parts[3]['max']*audit['valid']/audit['total']),2)
            parts[3]['desc']=f"可核用量 {audit['valid']} / {audit['total']}，冲突或不可比 {audit['conflict']}，零输入 {audit['zero']}"
        if d.get('missingModel'):caps.append('必测型号未列入渠道目录')
        if policy.get('vision') and rows.get('image',{}).get('result')!='通过':caps.append('必测图片未交付')
        if policy['profile']=='tool' and rows.get('nested',{}).get('result')!='通过':caps.append('必测嵌套结构未交付')
        if any(r.get('wireIssue') for r in d['rows']):caps.append('流式事件顺序或终态异常')
    if any(r.get('task')=='json_schema' and r['result']!='通过' for r in d['rows']):caps.append('结构化输出未通过')
    def obs(c,k):return rows.get(c,{}).get(k)
    def ok(c):return obs(c,'result')=='通过'
    for name,weight,cs in GROUPS:
        codes=[c for c in cs.split(',') if c in rows]
        valid=[c for c in codes if obs(c,'status')==200 and not obs(c,'diagnosis')]
        passed=sum(ok(c) for c in valid)
        ratio=passed/len(codes) if codes and valid else None
        notes=[LABELS[CODES.index(c)]+' '+str(obs(c,'result')) for c in codes]
        if name=='参数约束':
            notes.append('32 上限输出 '+str(obs('cap','generated') or '—'))
            checked=[]
            if ok('control'):
                if obs('cap','result') in ('通过','超出输出上限'):checked.append(ok('cap'))
                if obs('stop','result') in ('通过','内容不符'):checked.append(ok('stop'))
            if 'cap64' in rows:
                notes.append('64 上限输出 '+str(obs('cap64','generated') or '—'))
                if ok('control') and obs('cap64','result') in ('通过','超出输出上限'):checked.append(ok('cap64'))
                if obs('cap64','result')=='超出输出上限':caps.append('64 Token 上限异常')
                if ok('cap') and ok('cap64') and (obs('cap64','generated') or 0)<=(obs('cap','generated') or 0):
                    notes.append('增大上限后未见输出量增长')
                    if ok('control'):checked[-1]=False
                notes.append('嵌套 JSON '+acceptance.category(rows.get('nested',{})))
                for param in ('temperature','topP'):
                    counts=[]
                    for side in ('Low','High'):
                        opts=[obs(f'{param}{side}{i}','option') for i in range(3)]
                        counts.append(''.join(x or '—' for x in opts))
                    status='样本不足' if '—' in ''.join(counts) else ('两档频次相同' if sorted(counts[0])==sorted(counts[1]) else '两档频次有差异')
                    notes.append(param+' 低/高档 '+' / '.join(counts)+'，'+status+'，不推断生效')
            expected_checks=[c for c in codes if c.endswith('Check')]
            for c in expected_checks:
                if obs(c,'result') in ('按预期拒绝','越界仍返回答案'):
                    checked.append(obs(c,'result')=='按预期拒绝')
            ratio=sum(checked)/len(checked) if checked else None
            possible=1+int('stop' in codes)+len(expected_checks)+int('cap64' in rows)
            weight=round(5*len(checked)/possible,2) if checked else 5
            if any(obs(c,'result')=='越界仍返回答案' for c in codes):
                if not policy:caps.append('越界参数仍返回答案，需核对转发规则')
                else:
                    for c,positive in [('tempCheck','temperatureLow0'),('topCheck','topPLow0'),('thinkCheck','high')]:
                        if obs(c,'result')=='越界仍返回答案' and obs(positive,'result') in ('通过','已采样'):
                            caps.append('有效与越界参数均获答案，需核对转发规则')
                            break
            if obs('cap','result')=='超出输出上限':caps.append('输出上限异常')
            if policy and ok('control') and obs('stop','result')=='内容不符':caps.append('停止词未按预期截断')
        elif name=='前缀缓存':
            reads=[obs(c,'cacheRead') for c in codes]
            notes.append('读量 '+' / '.join(str(x) if x!=None else '—' for x in reads))
            ratio=None
            if passed==4 and None not in reads and all(obs(c,'inputCount') for c in codes):
                if any(not 0<=obs(c,'cacheRead')<=obs(c,'inputCount') for c in codes):
                    ratio=0
                    caps.append('缓存计量越界')
                elif max(reads[0],reads[2])<128 and min(reads[1],reads[3])>=.7*max(obs(c,'inputCount') for c in codes):
                    ratio=1
            notes.append('符合复用模式，未验证实扣' if ratio else '未确认复用')
        elif name=='推理能力':
            notes.append('思考用量 '+' / '.join(str(obs(c,'reasoningCount')) if obs(c,'reasoningCount')!=None else '有标记' if obs(c,'thinkingSeen') else '—' for c in codes))
            if len(valid)<2:ratio=None
            if ratio!=None and not ((obs('high','reasoningCount') or 0)>0 or obs('high','thinkingSeen')):
                weight=4
            notes.append('单题不推断档位生效')
        elif name=='上下文召回':
            counts=[obs(c,'inputCount') for c in codes]
            notes.append('输入 '+' / '.join(str(x) if x!=None else '—' for x in counts))
            ratio=sum(ok(c) and (obs(c,'inputCount') or 0)>=n for c,n in [('medium',7000),('long',28000)])/2 if ok('short') and len(valid)==3 and None not in counts else None
        elif name=='多模态' and valid:
            weight=round(4*len(valid)/len(codes),2)
            ratio=passed/len(valid)
        elif name=='流式稳定性':
            times=[obs(c,'ttft') for c in codes if ok(c) and obs(c,'ttft')!=None]
            fast=sum((obs(c,'ms') or 0)<=1000*d['rules']['seconds'] and ok(c) for c in codes)
            segmented=sum(ok(c) and (obs(c,'contentEvents') or 0)>1 for c in codes)
            ratio=(passed+fast+len(times)+segmented)/12 if len(codes)==3 else None
            notes.append(f'{passed}/3 完整，{fast} 次按时，{segmented} 次分段')
            gaps=[obs(c,'maxGapMs') for c in codes if ok(c) and obs(c,'maxGapMs')!=None]
            notes.append(f'最大内容间隔 {max(gaps):.0f} ms' if gaps else '未观察到分段内容')
            if times:notes.append(f'首内容中位 {statistics.median(times):.0f} ms，最大 {max(times):.0f} ms')
            if len(codes)==3 and passed<2:caps.append('重复流式交付不足')
        parts.append(dict(name=name,max=weight,value=round(weight*(ratio or 0),2),included=ratio!=None,desc=' · '.join(notes)))
    if d.get('depth') and not d.get('captureOnly'):
        from . import depth
        depth.adjust(d,g)
    if d.get('perf'):
        from . import performance
        performance.score(d,g)
    cover=round(sum(x['max'] for x in parts if x['included']),2)
    raw=math.floor(sum(x['value'] for x in parts if x['included'])+.5)
    score=min(79,raw) if caps else raw
    reasons=list(dict.fromkeys(caps+[x for x in g['reasons'] if x!='本轮未见关键异常']))
    label='不合格' if caps or raw+100-cover<80 else '待复核'
    if score>=80 and g['label']=='合格' and not reasons:label='合格'
    if label=='待复核' and not reasons:reasons.append('缺少可判定的双参考')
    if label=='不合格' and not reasons:reasons.append('已核实项失分超过 20 分')
    if d.get('calibrationPolicy') and d.get('mode')=='真实调用' and d.get('check')=='dual' and not (d.get('proof') or {}).get('calibrated'):
        reasons.append('双参考尚未通过独立校准')
        if label=='合格':label='待复核'
    if policy:
        if audit['conflict'] or audit['zero']:
            reasons.append('用量计数异常，需复核')
            if label=='合格':label='待复核'
        if any(x.get('result')=='越界仍返回答案' for x in rows.values()) and not any('越界参数' in reason for reason in caps):
            reasons.append('越界请求得到答案，缺有效对照')
            if label=='合格':label='待复核'
    if d.get('validationVersion') and d.get('mode')=='真实调用' and d.get('check')=='dual' and not (d.get('proof') or {}).get('calibrated'):
        reasons=[v for v in reasons if v!='双参考尚未通过独立校准']
        reasons.insert(0,'双参考未校准，验真不计分')
    if cover<100:reasons.append(f'{100-cover:.2f} 分缺少证据，未折算')
    g.update(version='validation-9' if d.get('perf') and d.get('validationVersion') and d.get('mode')=='真实调用' else 'service-7' if d.get('perf') else 'depth-1' if d.get('depth') else 'special-2' if policy else 'special-1',points=score,coverage=cover,raw=raw,label=label,reasons=reasons)
    return g
