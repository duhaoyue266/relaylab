import unittest,httpx,asyncio,sqlite3,json
from fastapi import FastAPI
from unittest.mock import patch
from relaylab import automatic as auto, grade, audit_api
from test_grade import batch

class Auto(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('create table reference_runs(data);create table route_projects(data);create table reports(id,data);')
        self.app=FastAPI()
        self.resolve=auto.register(self.app,self.db)
    async def test_model_list(self):
        calls=[]
        def handler(req):
            calls.append(str(req.url))
            return httpx.Response(200,json={'data':[{'id':'vendor/model'},{'id':'x','supported_endpoints':['responses']},{'id':'sk-private'}]})
        real=httpx.AsyncClient
        async with real(transport=httpx.ASGITransport(app=self.app),base_url='http://desk') as client:
            with patch.object(auto.transport,'check_destination',return_value='test'),patch.object(auto.httpx,'AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw)):
                d=(await client.post('/catalogue',json=dict(url='https://sample.test/v1',key='test-secret'))).json()
            self.assertEqual(calls,['https://sample.test/v1/models'])
            self.assertEqual(len(d['models']),2)
            self.assertNotIn('test-secret',str(d))
            x=dict(ticket=d['ticket'],models='x',key='test-secret')
            root,plan,_=self.resolve(x)
            self.assertEqual(plan['protocol'],'responses')
            with self.assertRaises(auto.HTTPException):self.resolve(x)
    def test_format(self):
        self.assertEqual(auto.catalogue({'models':[{'name':'models/gemini-x'}]},'chat'),{'gemini-x':'gemini'})
        self.assertEqual(auto.catalogue({'data':[dict(type='model',id='claude-test',display_name='x')]},'chat'),{'claude-test':'messages'})
        for bad in ['http://example.com','https://a.com?key=123','https://a.com@b.com','https://a.com/../test']:
            with self.assertRaises(ValueError):auto.target(bad)
    def test_weight(self):
        d=batch()
        d.update(check='dual',proof=dict(call='consistent'))
        def g():return grade.integrated(d,grade.score(d))
        self.assertEqual(g()['points'],90)
        d['settlements']=[dict(status='一致')]
        self.assertEqual(g()['points'],100)
        d['settlements'].append(dict(status='有差额'))
        self.assertEqual(g()['points'],79)
        for call in ('mixed','different','abstain'):
            d['proof']['call']=call
            self.assertLess(g()['points'],80)
        d.update(check='none',proof={})
        self.assertEqual(g()['points'],35)
    async def test_account(self):
        d=batch()
        d.update(id='demo',check='dual',proof=dict(call='consistent'))
        self.db.execute('insert into reports values(?,?)',('demo',json.dumps(d)))
        def save(x):d.update(x)
        audit_api.register(self.app,self.db,save,{},None)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://desk') as client:
            rows=['batch,seq,tx,type,amount,currency']+[f'demo,{i},tx{i},charge,0.00001,USD' for i in range(6)]
            res=await client.post('/ledger',json=dict(batch='demo',model='a',apply=True,csv='\n'.join(rows),card=dict(version='v1',currency='USD',input='1',cache='1',output='1',factor='1')))
            self.assertEqual(res.json()['applied'],'一致')
            self.assertEqual(grade.integrated(d,grade.score(d))['points'],100)

