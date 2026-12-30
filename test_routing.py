import asyncio,sqlite3,unittest,json
from unittest.mock import patch
import httpx
from fastapi import FastAPI
from relaylab import mixing as m,bank,routing,protocols

class Metrics(unittest.TestCase):
    def test_questions(self):
        self.assertEqual(bank.SIZE,60)
        self.assertEqual(len({bank.prompt(i,12)[1][0] for i in range(60)}),60)
        for i in range(60):self.assertEqual(len(set(bank.item(i)[2])),4)
    def test_ambiguity(self):
        a=['a']*60
        b=['b']*60
        bad=m.fit([a,b,b,a])
        self.assertFalse(bad['eligible'])
        ok=m.fit([a,a,b,b])
        self.assertEqual(m.classify(ok,a,.15)['call'],'consistent')
        self.assertEqual(m.classify(ok,b,.15)['call'],'different')
        self.assertEqual(m.classify(ok,['x']*60,.15)['call'],'abstain')
        self.assertEqual(m.classify(ok,[None]*7+a[7:],.15)['call'],'abstain')
        self.assertEqual(m.classify(ok,a[:30]+b[30:],.15)['cut'],30)
        self.assertIsNone(m.calibrate(ok,[a]*18))
        self.assertEqual(m.calibrate(ok,[a]*19)['threshold'],.10)
    def test_gates(self):
        obs=[dict(label='same',call='consistent')]*59+[dict(label='different',call='different')]*30
        self.assertEqual(m.summary(obs)['gates'],[True]*3)
        self.assertFalse(m.summary(obs[1:])['gates'][0])
    def test_reproducible(self):
        a=m.simulation(481,.08,4)
        self.assertEqual(a,m.simulation(481,.08,4))
        self.assertEqual(len(a['curves']),22)
        self.assertEqual(a['missing'],4)
        self.assertEqual(len(a['power']['rows']),24)
        self.assertTrue(all(r['alarm']+r['abstain']<=4 for r in a['power']['rows']))
    def test_routing_rates(self):
        import random
        for pattern in ['random','session','block','switch']:
            for rate in m.RATES:
                pick=m.mask(random.Random(5),rate,pattern)
                self.assertEqual(len(pick),round(rate*.6))
                self.assertTrue(pick<=set(range(60)))
        self.assertEqual(m.mask(random.Random(1),30,'switch'),set(range(42,60)))
    def test_unstable_reference(self):
        p=m.fit([['a']*60,['a']*60,['b']*60,['b']*60])
        self.assertIsNone(m.calibrate(p,[['b']*60]*40))
        self.assertIsNone(m.calibrate(p,[['a']*60]*30+[[None]*60]*10))

class Flow(unittest.IsolatedAsyncioTestCase):
    async def test_sealed(self):
        db=sqlite3.connect(':memory:')
        app=FastAPI()
        active={}
        async def parse(resp,p,r,start):
            r['status']=200
            obj=resp.json()
            return protocols.ADAPTERS[p].parse_response(200,obj),obj
        routing.register(app,db,active,parse)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://localhost') as c:
            async def get():return (await c.get('/routing')).json()['projects'][0]
            for p in ('chat','gemini','messages','responses'):
                res=await c.post('/routing',json=dict(action='create',a='a',b='b',protocol=p,region='local'))
                ident=res.json()['id']
                async def submit(action,**fields):
                    return await c.post('/routing',json=dict(id=ident,action=action,**fields))
                self.assertEqual((await submit('freeze')).status_code,400)
                for role in ['A','B','AA','BB','blind']:
                    if role=='blind':
                        self.assertTrue((await get())['eligible'])
                        self.assertEqual((await submit('freeze')).status_code,200)
                    self.assertEqual((await submit('collect',role=role,rate=50,pattern='switch')).status_code,200)
                    async with asyncio.timeout(12):
                        while active:await asyncio.sleep(.05)
                b=(await get())['batches'][-1]
                self.assertNotIn('prediction',b)
                self.assertIn('seal',b)
                self.assertNotIn('rows',(await submit('export')).json()['batches'][-1])
                self.assertEqual((await submit('reveal',batch=b['id'],label='mixed')).status_code,200)
                self.assertEqual((await submit('reveal',batch=b['id'],label='same')).status_code,400)
                self.assertEqual((await get())['batches'][-1]['prediction']['call'],'mixed')
                self.assertEqual((await submit('collect',role='null')).status_code,400)
        db.close()

