import json,unittest,asyncio
from relaylab import delivery,ledger,watch

class Observations(unittest.TestCase):
    def test_events(self):
        for p,first,last in [
            ('gemini',dict(candidates=[dict(content=dict(parts=[dict(text='secret',thought=True)]))]),dict(candidates=[dict(content=dict(parts=[dict(text='AB')]))])),
            ('chat',dict(choices=[dict(delta=dict(reasoning_content='secret'))]),dict(choices=[dict(delta=dict(content='AB'))])),
            ('messages',dict(type='content_block_delta',delta=dict(type='thinking_delta',thinking='secret')),dict(type='content_block_delta',delta=dict(type='text_delta',text='AB'))),
            ('responses',dict(type='response.reasoning_summary_text.delta',delta='secret'),dict(type='response.output_text.delta',delta='AB'))]:
            r=dict(ttft=None)
            delivery.event(p,[': heartbeat\n\n'],r,1)
            for t,x in [(20,first),(100,last),(500,last)]:
                delivery.event(p,['data: '+json.dumps(x)+'\n\n'],r,t)
            delivery.finish(r)
            self.assertEqual((r['firstEventMs'],r['firstThoughtMs'],r['ttft'],r['maxGapMs'],r['charsPerSecond']),(20,20,100,400,5))
            self.assertNotIn('secret',str(r))

    def test_counts(self):
        a=delivery.breakdown(dict(limit=6,rows=[
            dict(status=400,kind='专项',code='topCheck',result='按预期拒绝'),
            dict(status=400,kind='首次试连',result='HTTP 400'),
            dict(status=200,kind='生成',result='响应后超时'),
            dict(status=200,kind='生成',result='通过'),
            dict(status=None,kind='生成',result='发送中')]))
        self.assertEqual((a['finished'],a['positive'],a['rejected'],a['other400']),(4,3,1,1))
        self.assertEqual((a['passed'],a['core'],a['remaining'],a['interrupted']),(1,2,4,1))

    def test_windows(self):
        good=dict(result='通过',ttft=8,ms=20,status=200)
        bad=dict(result='响应后超时',ttft=None,ms=3000,status=200)
        s=delivery.metrics([good]*19+[bad],1)
        self.assertEqual((s['total'],s['onTime'],s['noText'],s['ms']['p95']),(20,19,1,None))
        self.assertEqual(delivery.metrics([good]*20,1)['ms']['p95'],20)

    def test_history(self):
        def doc(name,t,c='a',p='chat',result='通过'):
            return dict(id=name,epoch=t,date=name,models=['x'],channel=c,protocol=p,specialVersion=1,
                        mode='真实调用',suite='v1',state='已完成',rules=dict(seconds=5),
                        rows=[dict(kind='生成',case='JSON',task='json_schema',result=result,seq=1)])
        prev=doc('old',1)
        cur=doc('new',4,result='字段不符')
        delivery.annotate([cur,doc('wrong',3,c='b'),doc('other',2,p='responses'),prev])
        self.assertEqual(cur['retest']['id'],'old')
        self.assertEqual(cur['retest']['lost'][0]['after'],1)
        self.assertNotIn('retest',prev)

    def test_write_rates(self):
        u=dict(input_tokens=10,output_tokens=4,cache_creation_input_tokens=12,cache_read_input_tokens=5,
               ephemeral_5m_input_tokens=10,ephemeral_1h_input_tokens=2)
        doc=dict(protocol='chat',mode='test',id='a',rows=[dict(kind='生成',protocol='messages',seq=1,result='通过',usage=u,model='x')])
        card=dict(input='1',cache='2',output='3',factor='1',version='v',currency='USD')
        def price():return ledger.reconcile(doc,dict(card=card))['rows'][0]
        self.assertIsNone(price()['fee'])
        card.update(write5='4',write60='5')
        self.assertEqual(price()['fee'],'0.00008200')
        self.assertEqual(price()['input'],27)
        u['ephemeral_5m_input_tokens']=11
        self.assertIsNone(price()['fee'])

    def test_watch(self):
        import desk
        async def check():
            for p in ('messages','responses','chat','gemini'):
                d=dict(model='demo',stream=True,protocol=p,rows=[],live=False)
                r=await watch.probe(d,'','',desk.consume,desk.mock,lambda _:None)
                self.assertEqual(r['result'],'通过',p)
                self.assertIsNotNone(r['ttft'])
                self.assertIn('endMs',r)
        asyncio.run(check())
