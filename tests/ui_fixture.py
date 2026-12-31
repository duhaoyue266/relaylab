"""Isolated UI check. No external transport is enabled."""
import os,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
tmp=tempfile.TemporaryDirectory()
os.environ.update(RELAYLAB_PORT='18789',RELAYLAB_DATA=tmp.name,RELAYLAB_HISTORY_SOURCE=str(Path(tmp.name)/'missing'))
import desk,httpx,re,json
from relaylab import automatic,transport,native
def check(url,allowlist,**kwargs):
    if url not in ('https://generativelanguage.googleapis.com','https://fixtures.invalid','http://fixtures.invalid:3001'):raise ValueError()
def fake(req):
    if req.url.host=='generativelanguage.googleapis.com':
        return httpx.Response(200,json=dict(models=['models/gemini-fixture-a','models/gemini-fixture-b']))
    if req.method=='GET':
        return httpx.Response(200,json={'data':[{'id':'claude-test','type':'model','display_name':'Claude test'},{'id':'demo-chat','supported_endpoints':['gemini','chat']},{'id':'test-gemini','supported_endpoints':['gemini','messages']}]})
    body=json.loads(req.content)
    if req.url.path!='/v1/messages':
        return httpx.Response(500,json={'error':dict(type='new_api_error',message='No available channel')})
    assert req.url.path=='/v1/messages'
    text=json.dumps(body['messages'],ensure_ascii=False)
    if 'MK' not in text:
        return native.fixture('messages','未知',model='claude-test')
    marker=re.findall('MK[A-Z0-9]{8}',text)[-1]
    arg='ORD-'+marker
    answer=marker
    if 'output_config' in body:
        answer=json.dumps({'order_id':'SO-'+marker,'amount':float(re.search(r'amount.*?([0-9]+\.[0-9]+)',text)[1]),'currency':'CNY'})
    if 'tool_result' in text:answer=re.findall(r'R[a-f0-9]{8}',text)[-1]
    return native.fixture('messages',answer,body.get('stream'),bool(body.get('tools')) and not 'tool_result' in text,arg,model='claude-test')
transport.check_destination=desk.check_destination=check
real=httpx.AsyncClient
httpx.AsyncClient=lambda **kw:real(transport=httpx.MockTransport(fake),**kw)
desk.uvicorn.run(desk.app,host=desk.c.HOST,port=desk.c.PORT,access_log=False)

