"""Use only against the disposable tests/ui_fixture.py process."""
import asyncio,os,re,sys
from pathlib import Path
import httpx
from mcp import Client,StdioServerParameters

async def run():
    root='http://127.0.0.1:18789'
    async with httpx.AsyncClient(base_url=root,trust_env=False) as api:
        html=(await api.get('/')).text
        h={'Origin':root,'X-Op':re.search("'X-Op':'([^']+)'",html)[1]}
        grant=(await api.post('/grants',headers=h,json=dict(action='create',kind='api',hours=24))).json()
        try:
            for enabled in ('0','1'):
                params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).resolve().parents[1]/'relaylab_mcp.py')],
                    env={'RELAYLAB_URL':root,'RELAYLAB_TOKEN':grant['secret'],'RELAYLAB_ENABLE_RUN':enabled})
                async with Client(params) as bridge:
                    result=await bridge.list_tools()
                    names=[t.name for t in getattr(result,'tools',result)]
                    assert len(names)==(6 if enabled=='1' else 3),names
                    for name in ['list_reports','channel_profiles']:
                        answer=await bridge.call_tool(name,{})
                        assert not getattr(answer,'isError',False) and not getattr(answer,'is_error',False),name
                        assert grant['secret'] not in str(answer)
                    print('stdio OK',names)
        finally:
            await api.post('/grants',headers=h,json=dict(action='revoke',id=grant['id']))

if __name__=='__main__':asyncio.run(run())
