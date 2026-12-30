"""Wire contracts shared by inspection, reference collection and monitoring."""
import json
import httpx

ROOT={'chat':'https://api.openai.com','responses':'https://api.openai.com',
      'gemini':'https://generativelanguage.googleapis.com','messages':'https://api.anthropic.com'}
END={'chat':'stop','gemini':'STOP','responses':'completed','messages':'end_turn'}

def auth(p,key):
    if p=='messages':return {'x-api-key':key,'anthropic-version':'2023-06-01'}
    if p=='gemini':return {'x-goog-api-key':key}
    return {'Authorization':'Bearer '+key}

def request(p,model,msgs,stream=False,tools=None,schema=None):
    if p=='chat':
        return '/v1/chat/completions',dict(model=model,messages=msgs,max_completion_tokens=1024)
    if p=='gemini':
        return '/v1beta/models/'+model+':generateContent',dict(contents=[
            dict(role='model' if m['role']=='assistant' else 'user',parts=[dict(text=m['content'])]) for m in msgs],generationConfig=dict(maxOutputTokens=1024))
    fn=tools[0]['function'] if tools else None
    if p=='messages':
        body=dict(model=model,messages=msgs,max_tokens=1024,stream=stream)
        if fn:
            body.update(tools=[dict(name=fn['name'],description=fn['description'],input_schema=fn['parameters'])],tool_choice={'type':'any'})
        if schema:body['output_config']={'format':{'type':'json_schema','schema':dict(schema,additionalProperties=False)}}
        return '/v1/messages',body
    body=dict(model=model,input=msgs,max_output_tokens=1024,stream=stream,store=False)
    if fn:
        body.update(tools=[dict(fn,type='function',strict=False)],tool_choice='required')
    if schema:body['text']={'format':dict(type='json_schema',name='order',strict=True,schema=dict(schema,additionalProperties=False))}
    return '/v1/responses',body

def receipt(p,obj,arg,expected,body):
    claude=p=='messages'
    items=obj.get('content' if claude else 'output',[])
    calls=[x for x in items if x.get('type')==('tool_use' if claude else 'function_call')]
    if len(calls)!=1 or calls[0].get('name')!='lookup_status':return '工具选择错误'
    call=calls[0]
    ident=call.get('id' if claude else 'call_id')
    args=call.get('input') if claude else json.loads(call['arguments'])
    if not ident or args!={'order_id':arg}:return '工具参数错误'
    result='已受理。只输出回执码 '+expected
    if claude:
        if obj.get('stop_reason')!='tool_use':return '协议未完成'
        body['messages'] += [dict(role='assistant',content=items),dict(role='user',content=[dict(type='tool_result',tool_use_id=ident,content=result)])]
    else:
        if obj.get('status')!='completed':return '协议未完成'
        body['input'] += items+[dict(type='function_call_output',call_id=ident,output=result)]
    body['tool_choice']='auto'
    return '通过'

def fixture(p,text,stream=False,tool=False,arg=None,broken=False,model='demo-model'):
    if p=='messages':
        block=dict(type='tool_use',id='tool1',name='lookup_status',input={'order_id':arg}) if tool else dict(type='text',text=text)
        obj=dict(model=model,content=[block],stop_reason='tool_use' if tool else 'end_turn',
                 usage=dict(input_tokens=40,output_tokens=5,cache_creation_input_tokens=0,cache_read_input_tokens=0))
        events=[dict(type='message_start',message={'usage':{'input_tokens':40}}),
                dict(type='content_block_start',index=0,content_block={'type':'text','text':''}),
                dict(type='content_block_delta',index=0,delta={'type':'text_delta','text':text}),
                dict(type='content_block_stop',index=0),
                dict(type='message_delta',delta={'stop_reason':'end_turn'},usage=obj['usage']),dict(type='message_stop')]
    else:
        item=dict(type='function_call',name='lookup_status',call_id='tool1',arguments=json.dumps({'order_id':arg})) if tool else dict(type='message',content=[dict(type='output_text',text=text)])
        obj=dict(model=model,status='completed',output=[item],usage=dict(input_tokens=40,input_tokens_details=dict(cached_tokens=0),output_tokens=5,total_tokens=45))
        events=[dict(type='response.created'),dict(type='response.output_text.delta',delta=text),dict(type='response.completed',response=obj)]
    if not stream:return httpx.Response(200,json=obj)
    data=''.join('event: '+e['type']+'\ndata: '+json.dumps(e)+'\n\n' for e in (events[:-1] if broken else events))
    return httpx.Response(200,text=data,headers={'content-type':'text/event-stream'})

