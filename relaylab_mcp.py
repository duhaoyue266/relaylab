"""Local stdio bridge. No credentials in tool parameters or return values."""
import os,re
from urllib.parse import urlsplit
import httpx
from mcp.server.mcpserver import MCPServer

server=MCPServer('RelayLab',log_level='WARNING')

async def call(path,data=None,nonce=None):
    base=os.environ['RELAYLAB_URL'].rstrip('/')
    u=urlsplit(base)
    if u.scheme!='https' and not (u.scheme=='http' and u.hostname=='127.0.0.1'):raise ValueError('需要 HTTPS 或本机服务')
    headers={'Authorization':'Bearer '+os.environ['RELAYLAB_TOKEN']}
    if nonce:headers['Idempotency-Key']=nonce
    async with httpx.AsyncClient(timeout=45,trust_env=False,follow_redirects=False) as client:
        resp=await client.request('POST' if data else 'GET',base+'/v1/'+path,headers=headers,json=data)
    if not resp.is_success:raise ValueError('RelayLab HTTP '+str(resp.status_code))
    return resp.json()

def ident(text):
    if not re.fullmatch('[0-9a-f]{16,64}',text):raise ValueError('编号不正确')
    return text

@server.tool()
async def list_reports(limit:int=10,offset:int=0)->dict:
    """List sanitized assessment summaries, newest first."""
    return await call(f'reports?limit={limit}&offset={offset}')

@server.tool()
async def get_report(report_id:str)->dict:
    """Read one assessment by ID, including its status and scores."""
    return await call('reports/'+ident(report_id))

@server.tool()
async def channel_profiles()->list:
    """Read internal channel history over the last 30 days."""
    return await call('channels')

def credentials():
    return dict(url=os.environ['RELAYLAB_TARGET'],key=os.environ['RELAYLAB_TARGET_KEY'])

if os.getenv('RELAYLAB_ENABLE_RUN')=='1':
    @server.tool()
    async def list_models()->dict:
        """Read the configured HTTPS channel catalogue and request ceilings."""
        return await call('models',credentials())

    @server.tool()
    async def start_assessment(model:str,request_id:str,max_requests:int,confirm_paid:bool)->dict:
        """Start a paid test only after explicit user approval. Reuse request_id on retry."""
        if not confirm_paid or not 1<=max_requests<=int(os.getenv('RELAYLAB_MAX_REQUESTS','150')):raise ValueError('需要授权或超出本地上限')
        return await call('assessments',dict(credentials(),model=model,confirm=True,maxRequests=max_requests),request_id)

    @server.tool()
    async def cancel_assessment(group_id:str)->dict:
        """Cancel an active group created by this token; in-flight work may still be billed."""
        return await call('assessments/'+ident(group_id)+'/cancel',{'cancel':True})

if __name__=='__main__':
    server.run(transport='stdio')
