"""Deterministic, per-attempt service quality. No inferred identity or billing facts."""
from .ledger import meter
from math import floor

def score(d):
    policy={'version':'service-1','threshold':80}
    if d.get('version')=='pair-1':return dict(policy,label='专项研究',points=None)
    rows=[r for r in d['rows'] if r['kind']=='生成']
    if d['state']=='运行中':return dict(policy,label='测评中',points=None)
    if not rows:return dict(policy,label='未完成',points=None)
    if len(d.get('plan',[]))==1:return dict(policy,label='试连成功' if all(r['result']=='通过' for r in rows) else '试连失败',points=None)
    if d['state'] not in ('已完成','安全暂停'):return dict(policy,label='未完成',points=None)
    n=max(len(rows),d['limit'])
    passed=[r for r in rows if r['result']=='通过']
    fast=[r for r in passed if r.get('ms')!=None and r['ms']<=30000]
    clean=[]
    for r in rows:
        u=r['usage']
        m=meter(u,d['protocol'])
        if not m['invalid'] and not m['notes'] and m['input'] is not None and m['output'] is not None:
            clean.append(r)
    parts=[]
    def add(name,weight,good,total):
        parts.append(dict(name=name,max=weight,value=round(weight*len(good)/total,2),
                          count=len(good),total=total,seq=[r['seq'] for r in good]))
    add('任务交付',45,passed,n)
    add('请求可靠性',15,[r for r in rows if r.get('status')==200 and r['result'] not in ('响应后超时','协议未完成','连接或解析失败','发送中')],n)
    add('响应速度',10,fast,n)
    add('用量完整性',10,clean,n)
    models=d.get('models') or list(dict.fromkeys(r['model'] for r in rows))
    issues=[]
    for name,tags in [('流式输出',('stream','流式增量与终态')),('工具调用',('tool','本地工具往返（两步）'))]:
        group=[r for r in rows if r['case'] in tags]
        good=[r for r in group if r in passed and (r['case']!=tags[1] or name!='工具调用' or any(
            x['case']=='工具回执' and x['model']==r['model'] and x.get('seed')==r.get('seed') for x in passed))]
        add(name,10,good,max(len(models),len(group)))
        if len(good)<parts[-1]['total']:issues.append(name+'未全部通过')
    raw=floor(sum(x['value'] for x in parts)+.5)
    caps=[]
    if len(passed)/n<.8:caps.append('交付率低于 80%')
    if any(not any(r['model']==model for r in passed) for model in models):caps.append('有型号未成功交付')
    if issues:caps+=issues
    if d['state']=='安全暂停':caps.append('异常暂停')
    points=min(raw,79) if caps else raw
    timeouts=sum('超时' in r['result'] for r in rows)
    reasons=([f'{timeouts} 次请求超时'] if timeouts else [])+caps
    if not reasons and len(passed)<n:reasons.append(f'{n-len(passed)} 次未通过或未执行')
    if len(fast)<len(passed):reasons.append('部分响应超过 30 秒或缺少耗时')
    if len(clean)<len(rows):reasons.append('用量信息缺失或冲突')
    return dict(policy,points=points,label='合格' if points>=80 else '不合格',parts=parts,raw=raw,
                caps=caps,reasons=reasons,passed=len(passed),planned=n,simulated='模拟' in d['mode'])

def integrated(d,service):
    if service['points'] is None:return service
    if d.get('policy')=='trust-4':
        from .engine import grade
        return grade(d)
    rows=d['rows']
    proof=d.get('proof',{})
    call=proof.get('call','abstain')
    verified=call=='consistent'
    dual=d['check']=='dual'
    reasons=[]
    identity=35 if verified else 0
    routing=20 if dual and verified else 0
    if call=='mixed':reasons.append('疑似混合路由，需复验')
    elif call=='different':reasons.append('模型行为偏离参考')
    elif not verified:reasons.append('缺少有效原厂对照')
    if not dual:reasons.append('缺少双模型掺水证据')
    versions={r.get('version_hash') or r.get('returned_hash') for r in rows}-{None}
    changed=proof.get('versionChange') or len(versions)>1
    if changed:reasons.insert(0,'同批返回版本出现变化，需复核')
    elif any(r.get('model_match') is False for r in rows):reasons.append('返回型号与请求名称不同，需核对别名')
    clean=0
    metered=0
    for r in rows:
        m=meter(r['usage'],d['protocol'])
        metered+=int(not m['invalid'] and m['input'] is not None and m['output'] is not None)
        clean+=int(not m['invalid'] and not m['notes'] and m['input'] is not None and m['output'] is not None)
    usage=round((7*metered+3*clean if d.get('policy')=='trust-3' else 10*clean)/max(len(rows),1),2)
    ledger=d.get('settlements',[])
    bill=ledger[-1] if ledger else {}
    paid=bill.get('status')=='一致'
    mismatch=bill.get('status')=='有差额'
    if mismatch:reasons.append('扣费存在差额')
    elif not paid:reasons.append('实际扣费未核实')
    if clean<len(rows):reasons.append('用量缺失或冲突')
    delivery=round(sum(x['value'] for x in service['parts'] if x['name']!='用量完整性')/3.6,2)
    parts=[dict(name=k,max=w,value=v) for k,w,v in [
        ('模型真实性',35,identity),('掺水检测',20,routing),('Token 计量',10,usage),('扣费核对',10,10 if paid else 0),('服务质量',25,delivery)]]
    revised=d.get('policy')=='trust-3'
    if revised:
        observed=[call in ('mixed','different','consistent'),dual and call in ('mixed','different','consistent'),True,paid or mismatch,True]
        for item,used in zip(parts,observed):item['included']=used
    denominator=sum(a['max'] for a in parts if a.get('included',True))
    raw=floor(100*sum(a['value'] for a in parts)/denominator+.5)
    caps=service['caps'][:]
    if mismatch:caps.append('扣费存在差额')
    if changed:caps.append('版本变化')
    if call in ('mixed','different') or (not revised and (not verified or not dual)):caps.append('验真证据未通过')
    if revised and call=='abstain' and d['check']!='none':reasons.insert(0,'验真样本不足，需复核')
    if not (metered if revised else clean):caps.append('无可核用量')
    points=min(raw,79) if caps else raw
    label='合格' if points>=80 else '不合格'
    if revised and not verified and call=='abstain':
        label='基础'+label
    if revised and d['check']=='none':
        reasons=[r for r in reasons if r not in ('缺少有效原厂对照','缺少双模型掺水证据')]
        reasons.insert(0,'无匹配基线，身份与掺水未核实')
    if revised and d['check']=='public':reasons.insert(0,'社区行为参考，非原厂认证')
    return dict(service,version='trust-3' if revised else 'trust-2',coverage=denominator,raw=raw,points=points,label=label,
                parts=parts,caps=caps,reasons=list(dict.fromkeys(service['caps']+reasons+service['reasons'])),service=service)
