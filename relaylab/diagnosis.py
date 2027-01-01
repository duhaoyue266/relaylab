"""Safe, bounded observations. Do not store untrusted upstream text or headers."""
import json,re
import httpx

NAMES={'chat':'Chat','responses':'Responses','messages':'Messages','gemini':'Gemini 原生'}
ACTIONS={
'认证失败':'核对密钥及其有效期。','权限不足':'核对渠道分组与模型权限。','额度不足':'核对余额及消费上限。','限流':'等待限流窗口结束后再测。',
'无可用渠道':'请供应商核对该型号的渠道分配和可用额度。','型号不可用':'核对模型版本、目录别名和分组权限。',
'接口不匹配':'确认渠道对外支持的接口和版本路径。','参数校验失败':'核对模型的参数与输出限制。',
'网关或服务端错误':'请供应商按请求时间查网关和上游日志。','上游等待超时':'核对网关超时与上游队列。','重定向已阻止':'请填写最终服务地址。',
'服务过载':'稍后再试，核对上游负载。','连接失败':'核对网络、DNS 和证书。','响应解析失败':'检查是否返回了页面、空正文或非预期协议。','请求超时':'请求可能已经计费，未自动重发。'}
BLOCK={'认证失败','权限不足','限流','额度不足','重定向已阻止'}
def category(status,text=''):
    if status and 300<=status<400:return '重定向已阻止'
    if status==401:return '认证失败'
    for pattern,kind in [
        ('insufficient_quota|insufficient balance|insufficient funds|quota exhausted|余额不足|额度不足|credit balance','额度不足'),
        ('invalid_api_key|invalid api key|令牌无效|密钥无效|invalid token','认证失败'),
        ('rate.limit|too many requests|限流','限流')]:
        if re.search(pattern,text,re.I):return kind
    if status in (402,403,429):return {402:'额度不足',403:'权限不足',429:'限流'}[status]
    for pattern,kind in [
        ('no available channel|无可用渠道|暂无可用渠道|no viable provider','无可用渠道'),
        ('model_not_found|unknown model|model.*(not found|does not exist|deprecated)|模型不存在|模型已下线','型号不可用'),
        ('unsupported endpoint|unknown route|not implemented|unsupported protocol|不支持.*接口','接口不匹配'),
        ('invalid_argument|unsupported_parameter|invalid parameter|参数错误','参数校验失败')]:
        if re.search(pattern,text,re.I):return kind
    if status in (404,405,415,501):return '接口不匹配'
    if status in (400,422):return '参数校验失败'
    if status in (408,504):return '上游等待超时'
    if status in (503,529):return '服务过载'
    return '网关或服务端错误' if status and status>=500 else '响应解析失败'

async def error_info(resp,r):
    buf=bytearray()
    try:
        async for piece in resp.aiter_bytes():
            buf.extend(piece[:16384-len(buf)])
            if len(buf)>=16384:break
    except httpx.HTTPError:pass
    text=buf.decode('utf8','replace')
    try:
        obj=json.loads(text)
        if isinstance(obj,dict):
            e=obj.get('error',obj)
            if isinstance(e,dict):
                r['fields']=[k for k in ('message','type','param','code','status') if k in e]
                r['errorCodes']=[v for v in ('new_api_error','invalid_request_error','invalid_argument','model_not_found','insufficient_quota','invalid_api_key','rate_limit_error','unsupported_parameter','resource_exhausted','unavailable') if v in text.lower()]
                r['parameters']=[p for p in ('max_tokens','max_completion_tokens','temperature','top_p','topP','thinkingLevel','thinking_level','reasoning.effort','reasoning_effort','tools','response_format','model') if p in text]
    except (ValueError,RecursionError):pass
    r['unsupported']=any(x in text.lower() for x in ('unsupported_parameter','not supported','does not support','不支持'))
    if r.get('task')=='special':
        r['rangeError']=any(x in text.lower() for x in ('out of range','must be between','must be in','at least','less than','greater than','invalid value','invalid enum','expected one of','supported values','valid values','范围','取值'))
    r['diagnosis']=category(resp.status_code,text)
    r['bodyType']='JSON' if 'json' in resp.headers.get('content-type','') else '非 JSON' if buf else '空响应'
    wait=resp.headers.get('retry-after','')
    if re.fullmatch('[0-9]{1,7}',wait):r['retryAfter']=int(wait)
    elif wait:
        from email.utils import parsedate_to_datetime
        import time,math
        try:r['retryAfter']=max(0,math.ceil(parsedate_to_datetime(wait).timestamp()-time.time()))
        except (ValueError,TypeError,OverflowError,OSError):r['retryUnknown']=True

def reason(r):
    if r.get('diagnosis'):return r['diagnosis']
    if '超时' in r['result']:return '请求超时'
    return category(r.get('status'))

def fallback(r):
    return (not r.get('networkTimeout') and reason(r) not in BLOCK and
            (r.get('status') in (400,404,405,415,422,500,501,502,503) or
             (r.get('status')==200 and r['result'] in ('协议未完成','连接或解析失败','接口错误'))))

def describe(d):
    rows=d['rows']
    bad=[r for r in rows if r['result'] not in ('通过','发送中','已采样','参考相符','按预期拒绝') and (r.get('diagnosis') or not r.get('status') or r['status']!=200 or '超时' in r['result'])]
    notes=[]
    for r in bad:
        status=r.get('status')
        kind=reason(r)
        label=NAMES.get(r.get('protocol',d['protocol']),'')
        key=(label,status,kind)
        if notes and notes[-1]['key']==key:
            notes[-1]['count']+=1
        else:notes.append(dict(key=key,count=1,advice=ACTIONS.get(kind,'请检查请求明细。')))
    return [f"{p} · {('HTTP '+str(s)) if s else '未取得状态'} × {i['count']} · {k}。{i['advice']}" for i in notes for p,s,k in [i['key']]]

def annotate(d):
    if not d.get('check'):return
    rows=d['rows']
    d['diagnostics']=describe(d)
    if d.get('switched'):
        d['diagnostics'].insert(0,'已改用 '+NAMES[d['protocol']]+' 完成试连。原接口失败单列，不代表已经确定故障根因。')
    g=d.get('grade',{})
    if not d.get('specialVersion') and not g.get('legacy') and g.get('evidence') and g.get('points')!=None and g.get('parts'):
        earned=round(sum(x['value'] for x in g['parts']),2)
        g['legacy']=f"旧版折算 · 实得 {earned} / {g.get('coverage',100)}"
        g['label']='旧版 · '+g['label']
        issues=['结构化输出未通过'] if any(r.get('task')=='json_schema' and r['result']!='通过' for r in rows) else []
        g['reasons']=[g['legacy']]+issues+g['reasons']
    n=sum(r['kind']=='生成' and r['result']!='发送中' for r in rows)
    d['unexecuted']=max(0,d['limit']-n)
    if d['state'] in ('运行中','排队中'):
        d['grade']=dict(points=None,label=d['state'] if d['state']=='排队中' else '测评中',version='delivery-5')
        return
    valid=any(r['kind']=='生成' and r['status']==200 and r['result'] in ('通过','内容不符','JSON 无效','字段不符','工具参数错误','工具选择错误') for r in rows)
    if d['state']!='已完成' or not valid or (d.get('suite') and not d.get('proof') and d.get('check') not in ('none','enroll') and not any(r['kind']=='验真' for r in rows)):
        msg=[d['reservation']['reason']] if d.get('reservation',{}).get('reason') else d['diagnostics'] or [d['state'] if d['state']!='已完成' else '没有足够的有效响应']
        d['grade']=dict(points=None,label='测评未完成',version='delivery-5',reasons=msg,
                        detail=f"已记录 {len(rows)} 次尝试，未执行 {d['unexecuted']} 个功能或能力步骤。未完成项不判失败。")
