"""Isolated authentication and API lifecycle test, no upstream traffic."""
import asyncio,json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
tmp=tempfile.TemporaryDirectory()
os.environ.update(RELAYLAB_DATA=tmp.name,RELAYLAB_HISTORY_SOURCE=str(Path(tmp.name)/'none'))
import desk
from relaylab import publishing,automatic
base=f'http://127.0.0.1:{desk.c.PORT}'

class Publish(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=desk.app),base_url=base)
        self.addAsyncCleanup(self.client.aclose)
        self.h={'Origin':base,'X-Op':desk.token}
    async def admin(self,**fields):
        r=await self.client.post('/grants',json=fields,headers=self.h)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    async def test_share(self):
        d=dict(id='abc',date='2027-01-01 00:00',models=['sensitive-model'],mode='真实调用',state='已完成',protocol='chat',
               check='none',channel='secret-host',rows=[{'result':'secret-answer'}],grade=dict(points=83,label='合格',version='old',
               parts=[dict(name='模型能力',value=3,max=4,desc='private-key')]))
        self.assertNotIn('secret',json.dumps(publishing.summary(d,True)))
        self.assertEqual(publishing.profiles([dict(d,epoch=time.time())])[0]['median'],83)
        async def reports():return [d]
        from fastapi import FastAPI
        app=FastAPI()
        publishing.register(app,desk.db,{},reports,None,None,desk.c.APP_ROOT)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=base) as api:
            async def create():
                res=await api.post('/grants',json=dict(action='create',kind='share',hours=1,report='abc'))
                return res.json()
            link=await create()
            d['grade']['points']=10
            async def read():
                return await self.client.post('/share/view',json=dict(secret=link['secret']))
            res=await read()
            self.assertEqual(res.json()['snapshot']['score'],83)
            for v in ('secret','sensitive','private-key'):self.assertNotIn(v,res.text)
            self.assertIn('no-store',res.headers['cache-control'])
            await self.admin(action='revoke',id=link['id'])
            self.assertEqual((await read()).status_code,404)
            link=await create()
            desk.db.execute('update grants set expires=0 where id=?',(link['id'],))
            self.assertEqual((await read()).status_code,404)

    async def test_auth(self):
        c=self.client
        self.assertEqual((await c.get('/v1/reports')).status_code,401)
        self.assertEqual((await c.post('/grants',json={})).status_code,403)
        g=await self.admin(action='create',kind='api',hours=24)
        h={'Authorization':'Bearer '+g['secret']}
        self.assertNotIn(g['secret'],(await c.get('/grants')).text)
        self.assertEqual((await c.get('/v1/reports',headers=h)).status_code,200)
        self.assertEqual((await c.get('/v1/channels',headers=h)).status_code,200)
        self.assertEqual((await c.post('/v1/assessments',headers=h,json={})).status_code,403)
        spec=(await c.get('/v1/openapi.json',headers=h)).json()
        self.assertIn('/v1/assessments',spec['paths'])
        self.assertNotIn('/grants',spec['paths'])
        await self.admin(action='revoke',id=g['id'])
        self.assertEqual((await c.get('/v1/reports',headers=h)).status_code,401)

    async def test_submit(self):
        g=await self.admin(action='create',kind='api',scope='run',hours=24)
        h={'Authorization':'Bearer '+g['secret'],'Idempotency-Key':'unique-test-nonce'}
        x=dict(model='demo',url='https://example.invalid',key='channel-secret',confirm=True,maxRequests=500)
        calls=[]
        async def stub(*args,**kw):
            calls.append(1)
            return x['url'],{'demo':'chat'}
        async def queue(*args,**kw):
            await args[5].wait()
            desk.active.pop(args[1],None)
        async def post():return await self.client.post('/v1/assessments',json=x,headers=h)
        with patch.object(automatic,'discover',stub),patch.object(desk.limits,'execute',queue):
            res=await post()
            self.assertEqual(res.status_code,202,res.text)
            self.assertEqual((await post()).json(),res.json())
            self.assertEqual(len(calls),1)
            x['maxRequests']=1
            self.assertEqual((await post()).status_code,409)
            self.assertNotIn('channel-secret',str(desk.db.execute('select * from api_requests').fetchall()))
            path='/v1/assessments/'+res.json()['group']+'/cancel'
            self.assertEqual((await self.client.post(path,headers=h)).status_code,200)
            await asyncio.sleep(0)

def tearDownModule():
    desk.db.close()
    tmp.cleanup()

if __name__=='__main__':unittest.main()
