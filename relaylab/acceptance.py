"""Versioned applicability rules. Directory metadata is a claim, never verification."""
import json
from . import native

PROFILES={'auto':'自动适配','text':'纯文本','tool':'工具业务','vision':'视觉业务'}
MEDIA=('image','audio','video','pdf')
def declarations(row):
    claims={}
    for key in ('input_modalities','inputModalities'):
        values=row.get(key)
        if isinstance(values,list):
            known={str(x).lower() for x in values}&{'text','image','audio','video','pdf'}
            if known:claims['media']=sorted(known)
    for k in ('context_length','inputTokenLimit','max_input_tokens'):
        if type(row.get(k))==int and row[k]>0:claims['context']=row[k];break
    if type(row.get('supports_tools'))==bool:claims['tools']=row['supports_tools']
    elif isinstance(row.get('supported_parameters'),list) and 'tools' in row['supported_parameters']:claims['tools']=True
    return claims

def configure(d,profile,claims):
    if profile not in PROFILES:raise ValueError()
    skip={}
    tool='必测' if profile=='tool' or (profile=='auto' and claims.get('tools')) else '可选'
    if profile=='text' or (tool!='必测' and claims.get('tools') is False):tool='不适用'
    if tool=='不适用':
        d['plan']=[t for t in d['plan'] if t['task_type']!='tool_roundtrip']
        d['limit']-=2
    for c in MEDIA:
        if profile=='text' or ('media' in claims and c not in claims['media'] and not (profile=='vision' and c=='image')):
            skip[c]='纯文本要求' if profile=='text' else '目录未声明输入类型'
    for c,n in [('medium',9000),('long',35000),('cold',5000),('hot',5000),('other',5000),('again',5000)]:
        if claims.get('context',999999)>=n:continue
        skip[c]='目录窗口低于测试长度'
    d['plan']=[t for t in d['plan'] if t.get('code') not in skip]
    d['acceptance']=dict(vision=profile=='vision' or (profile=='auto' and 'image' in claims.get('media',[])),profile=profile,title=PROFILES[profile],tool=tool,skip=skip,claims=claims)
    d['specialVersion']=2

def category(r):
    if r.get('result')=='发送中':return '执行中'
    if r.get('result')=='按预期拒绝':return '符合边界'
    if 'unsupported_parameter' in r.get('errorCodes',[]) or r.get('unsupported'):return '接口声明不支持'
    if r.get('status') in (400,404,415,422):return '接口拒绝，能力未知'
    if r.get('status')!=200 or r.get('diagnosis'):return '未取得有效响应'
    if r.get('result') in ('通过','已采样','已接受，效果未验证'):return '通过'
    return r.get('result','未执行')

def summary(d):
    a=d['acceptance']
    results=[]
    for key,title,required in [('json_schema','结构化输出',True),('stream','流式交付',True),
        ('tool_roundtrip','工具闭环',a['tool']=='必测'),('image','图片识别',a.get('vision')),('nested','嵌套结构',a['profile']=='tool')]:
        rows=[r for r in d['rows'] if r.get('task')==key or r.get('code')==key]
        skipped=key in a['skip'] or (key=='tool_roundtrip' and a['tool']=='不适用')
        result='未执行'
        if rows:
            result=next((category(r) for r in rows if category(r)!='通过'),'通过')
            if key=='tool_roundtrip' and len(rows)<2 and result=='通过':result='未完成'
        results.append(dict(name=title,scope='不适用' if skipped else '必测' if required else '可选',result=result))
    return results

def strict_json(text):
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):raise ValueError()
        return obj
    return json.loads(text,object_pairs_hook=unique)

def nested(d):
    p=d['protocol']
    expected={'items':[{'sku':'A7','qty':3},{'sku':'B2','qty':0}],'paid':False}
    item=dict(type='object',properties=dict(sku={'type':'string'},qty={'type':'integer'}),required=['sku','qty'],additionalProperties=False)
    schema=dict(type='object',properties=dict(items=dict(type='array',items=item),paid={'type':'boolean'}),required=['items','paid'],additionalProperties=False)
    msg=dict(role='user',content='按顺序将 A7 三件、B2 零件、尚未付款转为 JSON。items 数组每项 sku 和 qty，paid 是布尔值。只返回对象。')
    path,body=native.request(p,d['models'][0],[msg],schema=schema)
    if p=='chat':body['response_format']=dict(type='json_schema',json_schema=dict(name='cart',strict=True,schema=schema))
    if p=='gemini':body['generationConfig'].update(responseMimeType='application/json',responseJsonSchema=schema)
    return dict(path=path,body=body),expected,False

def same(actual,expected):
    if isinstance(expected,dict):return isinstance(actual,dict) and actual.keys()==expected.keys() and all(same(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(same(x,y) for x,y in zip(actual,expected))
    if isinstance(expected,float):return type(actual) in (int,float) and actual==expected
    return type(actual)==type(expected) and actual==expected

def sse(p,r):
    if r.get('wireIssue'):return False
    if p=='chat':return r.get('doneCount')==1 and r.get('finishCount')==1
    if p=='messages':return r.get('startCount')==1 and r.get('endCount')==1 and not r.get('openBlocks')
    if p=='responses':return r.get('startCount')==1 and r.get('endCount')==1
    return r.get('endCount')==1

def frame(p,r,obj,done=False):
    k=obj.get('type')
    def inc(key):r[key]=r.get(key,0)+1
    if done:
        if p=='chat':
            if not r.get('finishCount'):r['wireIssue']='结束哨兵早于完成原因'
            inc('doneCount')
        return
    if r.get('doneCount') or (p in ('messages','responses') and r.get('endCount')):r['wireIssue']='终态后仍有事件'
    if p=='chat':
        ch=(obj.get('choices') or [{}])[0]
        if r.get('finishCount') and ch.get('delta'):r['wireIssue']='完成后仍有增量'
        if ch.get('finish_reason'):inc('finishCount')
    elif p=='gemini':
        ch=(obj.get('candidates') or [{}])[0]
        if r.get('endCount') and ch.get('content'):r['wireIssue']='终态后仍有内容'
        if ch.get('finishReason'):inc('endCount')
    elif p=='messages':
        if k=='message_start':inc('startCount')
        elif k=='message_stop':inc('endCount')
        elif k in ('content_block_start','content_block_stop','content_block_delta'):
            i=obj.get('index')
            blocks=r.setdefault('openBlocks',[])
            if type(i)!=int or not 0<=i<4096 or not r.get('startCount'):r['wireIssue']='内容块索引或顺序异常'
            elif k=='content_block_start' and i not in blocks:blocks.append(i)
            elif k=='content_block_stop' and i in blocks:blocks.remove(i)
            elif k!='content_block_delta' or i not in blocks:r['wireIssue']='内容块未配对'
    elif p=='responses':
        if k=='response.created':inc('startCount')
        elif k=='response.output_text.delta' and not r.get('startCount'):r['wireIssue']='缺少响应起始事件'
        elif k in ('response.completed','response.failed','response.incomplete'):inc('endCount')
