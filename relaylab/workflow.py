"""No external tools. Validate the complete batch before replying with synthetic receipts."""
import hashlib,json,random
from . import acceptance,native

def values(d):
    a,b,c,x,y=random.Random(d['depth']['seed']).sample(range(101,997),5)
    return [f'S{a}',f'S{b}',f'S{c}'],[x,y]

def build(d):
    p=d['protocol']
    ids,nums=values(d)
    msg=f'一次并行调用 lookup_qty 分别查询 {ids[0]} 和 {ids[1]}，每单一次。若返回 moved，下一轮只查替代单号。集齐两笔有效数量后，只输出总和数字。'
    fn=dict(name='lookup_qty',description='查询本地模拟单据数量',parameters=dict(type='object',properties=dict(code=dict(type='string')),required=['code']))
    path,b=native.request(p,d['models'][0],[dict(role='user',content=msg)],tools=[dict(type='function',function=fn)])
    if p=='chat':
        b.update(tools=[dict(type='function',function=fn)],tool_choice='required')
        if d['rules']['family']!='GPT':b['max_tokens']=b.pop('max_completion_tokens')
    if p=='gemini':b['tools']=[dict(functionDeclarations=[fn])]
    return dict(path=path,body=b),str(sum(nums)),hashlib.sha256(msg.encode()).hexdigest()

def fixture(d,step):
    ids,_=values(d)
    codes=ids[2:] if step else ids[:2][::-1]
    calls=[dict(id='call_'+v,name='lookup_qty',args=dict(code=v)) for v in codes]
    p=d['protocol']
    if p=='gemini':return dict(candidates=[dict(content=dict(role='model',parts=[dict(functionCall=c) for c in calls]),finishReason='STOP')])
    if p=='messages':return dict(stop_reason='tool_use',content=[dict(type='tool_use',id=c['id'],name=c['name'],input=c['args']) for c in calls])
    if p=='responses':return dict(status='completed',output=[dict(type='function_call',call_id=c['id'],name=c['name'],arguments=json.dumps(c['args'])) for c in calls])
    return dict(choices=[dict(finish_reason='tool_calls',message=dict(role='assistant',tool_calls=[
        dict(type='function',id=c['id'],function=dict(name=c['name'],arguments=json.dumps(c['args']))) for c in calls]))])

def advance(d,r,obj,b,step):
    p=d['protocol']
    ids,nums=values(d)
    expected=ids[2:] if step else ids[:2]
    if r.get('stream'):return '协议未完成'
    try:
        if p=='chat':
            choice=obj['choices'][0]
            if choice['finish_reason']!='tool_calls':return '未发起工具调用'
            previous=choice['message']
            raw=previous['tool_calls']
        elif p=='gemini':
            choice=obj['candidates'][0]
            if choice['finishReason']!='STOP':return '协议未完成'
            previous=choice['content']
            raw=[x['functionCall'] for x in previous['parts'] if 'functionCall' in x]
        elif p=='messages':
            if obj['stop_reason']!='tool_use':return '未发起工具调用'
            previous=obj['content']
            raw=[x for x in previous if x['type']=='tool_use']
        else:
            if obj['status']!='completed':return '协议未完成'
            previous=obj['output']
            raw=[x for x in previous if x['type']=='function_call']
        if len(raw)!=len(expected):return '调用数量不符'
        calls=[]
        for call in raw:
            fn=call['function'] if p=='chat' else call
            if fn['name']!='lookup_qty':return '工具选择错误'
            args=fn['args'] if p=='gemini' else fn['input'] if p=='messages' else acceptance.strict_json(fn['arguments'])
            if not isinstance(args,dict) or set(args)!={'code'} or args['code'] not in expected:return '工具参数错误'
            ident=call.get('call_id' if p=='responses' else 'id')
            if not (p=='gemini' and ident is None) and (not isinstance(ident,str) or not ident or len(ident)>256):return '回执编号异常'
            code=args['code']
            result=dict(moved=ids[2]) if code==ids[1] else dict(qty=nums[0 if code==ids[0] else 1])
            calls.append((ident,code,result))
        if len(set(code for _,code,_ in calls))!=len(expected):return '重复查单'
        assoc=[k for k,_,_ in calls if k]
        if len(set(assoc))!=len(assoc):return '重复回执编号'
        if p=='chat':
            b['messages']+=[previous]+[dict(role='tool',tool_call_id=k,content=json.dumps(v)) for k,_,v in calls]
        elif p=='responses':
            b['input']+=previous+[dict(type='function_call_output',call_id=k,output=json.dumps(v)) for k,_,v in calls]
        elif p=='messages':
            b['messages']+=[dict(role='assistant',content=previous),dict(role='user',content=[
                dict(type='tool_result',tool_use_id=k,content=json.dumps(v),is_error='moved' in v) for k,_,v in calls])]
        else:
            b['contents']+=[previous,dict(role='user',parts=[dict(functionResponse=dict(name='lookup_qty',response=v,**({'id':k} if k else {}))) for k,_,v in calls])]
        if step and p!='gemini':b['tool_choice']='auto'
        return '通过'
    except (KeyError,TypeError,IndexError,ValueError,AttributeError):return '工具结构不符'
