import json,sqlite3,unittest
from fastapi import FastAPI,HTTPException
import httpx
from relaylab import privatebank as pb,native,queueing,selection

class Banks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.active={}
        self.app=FastAPI()
        async def reports():return []
        pb.register(self.app,self.db,self.active,reports)
        self.case=dict(rule='exact',prompt='private-example',expected='hidden-answer')
        self.bank=dict(name='支持',cases=[self.case])

    def test_assertions(self):
        self.assertTrue(pb.match(self.case,' hidden-answer '))
        self.assertFalse(pb.match(self.case,'Hidden-answer'))
        self.assertTrue(pb.match(dict(self.case,rule='contains'),'x hidden-answer'))
        case=dict(self.case,rule='json',expected='{"a":1,"b":false}')
        self.assertTrue(pb.match(case,'{"b":false,"a":1}'))
        self.assertFalse(pb.match(case,'{"b":0,"a":1}'))
        self.assertFalse(pb.match(case,'{"b":false,"a":2,"a":1}'))
        for p in native.ROOT:
            packet=pb.request(dict(protocol=p,models=['demo'],rules=dict(family='GPT')),self.case)
            self.assertIn('private-example',str(packet))
            self.assertNotIn('hidden-answer',str(packet))
        for bad in ([],[self.case]*21,[dict(self.case,rule='python')],[dict(self.case,prompt='sk-'+'a'*26)]):
            with self.assertRaises(ValueError):pb.validate(dict(name='x',cases=bad))

    async def test_store(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://desk') as api:
            ident=(await api.post('/banks',json=self.bank)).json()['id']
            self.assertEqual((await api.post('/banks',json=self.bank)).json()['id'],ident)
            data=(await api.get('/banks')).json()
            self.assertEqual(len(data),1)
            self.assertNotIn('hidden-answer',str(data))
            self.assertNotIn('private-example',str(data))
            url='https://example.test'
            opt=selection.bundle(url,'demo','chat',[],{})
            _,jobs=queueing.prepare([('demo',opt,[(q,{}) for q in opt['plans']])],url,'真实调用',[])
            d=jobs[0][0]
            routes={d['id']:(url,'fake')}
            with self.assertRaises(HTTPException):pb.attach(self.db,dict(bank=ident),jobs,routes)
            pb.attach(self.db,dict(bank=ident,sendQuestions=True),jobs,routes)
            self.assertEqual(d['budget'],opt['limit']+1)
            self.assertNotIn('private-example',str(d))
            self.assertIsNone(pb.summary(d)['score'])
            self.active['g']=True
            req=dict(action='delete',id=ident)
            self.assertEqual((await api.post('/banks',json=req)).status_code,409)
            self.active.clear()
            self.assertEqual((await api.post('/banks',json=req)).status_code,200)
            self.assertEqual((await api.get('/banks')).json(),[])

    def test_board(self):
        def row(i,label='合格',channel='a'):
            return dict(id=str(i),channel=channel,state='已完成' if label else '安全暂停',epoch=100,mode='真实调用',
                models=['m'],protocol='chat',acceptance=dict(profile='auto'),perf=dict(label='A · a',ladder=False,hours=0),
                performance=dict(base=dict(ttft=30,tps=10)),grade=dict(points=85 if label else None,label=label,coverage=95))
        data=[row(1),row(2),row(3),row(4,None),row(5,channel='b'),dict(row(6),mode='离线模拟')]
        result=pb.board(data,101)[0]['items']
        self.assertEqual(result[0]['rate'],75)
        self.assertIsNone(result[1]['rank'])
        self.assertEqual(pb.board(data,4000000),[])
