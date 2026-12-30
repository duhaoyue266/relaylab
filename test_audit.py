import asyncio,unittest
from relaylab import ledger,pair

class Audit(unittest.TestCase):
    def setUp(self):
        self.d=dict(id='batch1',mode='受控',protocol='chat',rows=[dict(seq=1,model='x',kind='生成',result='通过',usage=dict(prompt_tokens=14,cached_tokens=10,completion_tokens=1,total_tokens=15,input_tokens=0))])
        self.opts=dict(card=dict(version='v1',input='4',cache='0.2',output='20',factor='1',currency='USD'))
    def single(self,csv=''):
        self.opts['csv']='batch,seq,tx,type,amount,currency\n'+csv
        return ledger.reconcile(self.d,self.opts)['rows'][0]
    def test_zero(self):
        r=self.single()
        self.assertEqual(r['fee'],'0.00003800')
        self.assertIn('input_tokens',str(r['notes']))
    def test_refund(self):
        r=self.single('batch1,1,a,charge,0.00005,USD\nbatch1,1,b,refund,0.000012,USD')
        self.assertEqual(r['state'],'金额一致')
    def test_missing(self):
        del self.d['rows'][0]['usage']['cached_tokens']
        self.assertIsNone(self.single()['fee'])
    def test_pending(self):
        self.assertEqual(self.single('batch1,1,a,pending,1,USD')['state'],'待结算')
    def test_duplicates(self):
        with self.assertRaises(ValueError):self.single('batch1,1,a,charge,1,USD\nbatch1,1,a,charge,1,USD')
    def test_gemini(self):
        self.d['protocol']='gemini'
        self.d['rows'][0]['usage']=dict(promptTokenCount=40,cachedContentTokenCount=0,candidatesTokenCount=4,thoughtsTokenCount=1,totalTokenCount=45)
        self.assertEqual(self.single()['fee'],'0.00026000')
    def test_pairs(self):
        import httpx
        from relaylab.protocols import ADAPTERS
        async def parse(resp,p,r,start):
            r['status']=200
            return ADAPTERS[p].parse_response(200,resp.json()),resp.json()
        for p in ['chat','gemini','messages','responses']:
            for fp in ['correctness','fingerprint']:
                d=pair.create(dict(model='test',protocol=p,count=20,profile=fp))
                asyncio.run(pair.execute(d,{},asyncio.Event(),lambda _:None,parse))
                self.assertEqual(len(set(r['input_hash'] for r in d['rows'])),20)
                for i in range(0,40,2):self.assertEqual(d['rows'][i]['input_hash'],d['rows'][i+1]['input_hash'])
                stats=pair.stats(d)
                self.assertLess(stats['p'],.05)
                self.assertEqual(stats['valid'],20)
                if fp=='fingerprint':
                    self.assertEqual(stats['distance'],1)
                    for r in d['rows']:
                        r['choice']=pair.fingerprint.PROBES[(r['pair']-1)%4][2][0]
                    self.assertEqual(pair.stats(d)['p'],1)
                else:self.assertEqual(stats['official'],10)
                d['rows'].pop()
                self.assertEqual(pair.stats(d)['missing'],1)

