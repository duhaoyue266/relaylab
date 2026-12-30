import asyncio,unittest,time,json,sqlite3,httpx
from fastapi import FastAPI
from relaylab import reference,watch,ledger,native,protocols

async def consume(resp,p,r,start):
    obj=resp.json()
    r['status']=200
    return protocols.ADAPTERS[p].parse_response(200,obj),obj

class Lab(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=sqlite3.connect(':memory:')
        self.active={}
        app=FastAPI()
        reference.register(app,self.db,self.active,consume)
        watch.register(app,self.db,self.active,consume,lambda p,text,*args:native.fixture(p,text))
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://local')
    async def asyncTearDown(self):
        await self.client.aclose()
        self.db.close()
    async def ref(self,action,**args):
        res=await self.client.post('/references',json=dict(action=action,**args))
        res.raise_for_status()
        async with asyncio.timeout(10):
            while self.active:await asyncio.sleep(.025)
        return (await self.client.get('/references')).json()[0]
    async def test_gate_and_drift(self):
        b=await self.ref('capture',protocol='messages',model='demo-model',variant=1)
        self.assertEqual(b['eligibility'],'待复采')
        self.assertFalse(b['live'])
        pre=await self.client.post('/references',json=dict(action='compare',parent=b['id']))
        self.assertEqual(pre.status_code,400)
        a=await self.ref('calibrate',parent=b['id'])
        self.assertEqual(a['stats']['p'],1)
        self.assertEqual(reference.eligibility(b,[b,a]),'可筛查')
        x=await self.ref('compare',parent=b['id'],same=False)
        self.assertEqual(x['stats']['distance'],1)
        self.assertLess(x['stats']['p'],.05)
        y=await self.ref('compare',parent=b['id'],same=True)
        self.assertEqual(y['stats']['distance'],0)
        a['stats']['versionChange']=True
        self.assertEqual(reference.eligibility(b,[b,a]),'复采异常')
        b['ts']-=15*86400
        self.assertEqual(reference.eligibility(b,[b,a]),'已过期')
        y['region']='other'
        with self.assertRaises(ValueError):reference.comparison(b,y)
    async def test_key_required(self):
        for path,args in [('/references',dict(action='capture')),('/watches',dict(action='new'))]:
            res=await self.client.post(path,json=dict(args,protocol='responses',model='x',live=True))
            self.assertEqual(res.status_code,400)
    async def test_monitor(self):
        api=self.client
        res=await api.post('/watches',json=dict(action='new',protocol='responses',model='demo',limit=3,interval=60,threshold=15))
        ident=res.json()['id']
        await asyncio.sleep(.1)
        await api.post('/watches',json=dict(action='pause',id=ident))
        await asyncio.sleep(.1)
        d=(await api.get('/watches')).json()[0]
        self.assertEqual(d['state'],'已暂停')
        self.assertEqual(len(d['rows']),1)
        res=await api.post('/watches',json=dict(action='resume',id=ident))
        res.raise_for_status()
        await asyncio.sleep(2.4)
        d=(await api.get('/watches')).json()[0]
        self.assertEqual(d['state'],'已完成')
        self.assertEqual([a['message'] for a in d['alerts']],['校验失败','恢复'])
    def test_stop(self):
        d=dict(alerts=[],alarm=False,threshold=10,failures=0,state='运行中',rows=[],limit=12)
        for i in range(3):watch.update(d,dict(result='超时',seq=i,ms=90000,status=None,time='now'))
        self.assertEqual(d['state'],'安全暂停')
    def test_usage(self):
        a=ledger.meter(dict(input_tokens=20,cache_read_input_tokens=40,output_tokens=7),'messages')
        self.assertEqual(a['input'],60)
        self.assertFalse(a['invalid'])
        b=ledger.meter(dict(input_tokens=20,cache_creation_input_tokens=40,output_tokens=7),'messages')
        self.assertTrue(b['invalid'])
        z=ledger.meter(dict(input_tokens=30,cached_tokens=20,output_tokens=5,total_tokens=35),'responses')
        self.assertEqual(z['input'],30)
        self.assertFalse(z['invalid'])

