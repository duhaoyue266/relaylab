import asyncio,json,unittest
from relaylab import acceptance,delivery,limits,queueing,selection,special,ledger,engine,diagnosis

def make(profile='auto',claims=None):
    model='gemini-test'
    url='https://example.test'
    opt=selection.bundle(url,model,'gemini',[],{})
    opt['claims']=claims or {}
    return queueing.prepare([(model,opt,[selection.plan(url,model,'gemini',{})])],url,'真实调用',[],profile)[1][0][0]

class Stage5(unittest.TestCase):
    def test_profiles(self):
        d=make('text')
        self.assertEqual(d['limit'],16)
        self.assertFalse(any(t['task_type']=='tool_roundtrip' or t.get('code') in acceptance.MEDIA for t in d['plan']))
        claims=acceptance.declarations(dict(input_modalities=['text'],supports_tools=False,context_length=4096))
        self.assertIn('long',make('auto',claims)['acceptance']['skip'])
        self.assertTrue(make('auto',dict(media=['image']))['acceptance']['vision'])
        self.assertEqual(make('tool',claims)['acceptance']['tool'],'必测')
        self.assertNotIn('image',make('vision',claims)['acceptance']['skip'])
        self.assertEqual(make('auto',dict(tools=True))['acceptance']['tool'],'必测')

    def test_gates(self):
        for profile in ('tool','vision','text'):
            d=make(profile)
            d.update(state='已完成',rows=[])
            def add(task,case,**more):
                d['rows'].append(dict(seq=len(d['rows'])+1,task=task,case=case,status=200,ms=50,kind='生成',result='通过',
                    usage=dict(promptTokenCount=8,candidatesTokenCount=2,totalTokenCount=10,cachedContentTokenCount=0),**more))
            for t in ('short_text','multi_turn','stream','json_schema'):add(t,t)
            for i in range(12):add('ability','能力',index=i)
            g=engine.grade(d)
            if profile=='text':
                self.assertFalse(g['caps'])
                self.assertEqual(g['label'],'待复核')
            elif profile=='tool':self.assertIn('工具未闭环',g['caps'])
            else:self.assertIn('必测图片未交付',g['caps'])
            d['missingModel']='absent'
            self.assertIn('必测型号未列入渠道目录',engine.grade(d)['caps'])

    def test_json(self):
        with self.assertRaises(ValueError):acceptance.strict_json('{"x":{"a":1,"a":2}}')
        self.assertFalse(acceptance.same(dict(flag=0),dict(flag=False)))
        self.assertFalse(acceptance.same([1,2],[2,1]))
        for p in ('chat','messages','responses','gemini'):
            d=make()
            d['protocol']=p
            req,expected,_=special.build(d,'nested')
            self.assertIn('required',json.dumps(req))
            self.assertTrue(acceptance.same(acceptance.strict_json(json.dumps(expected)),expected))

    def test_wire(self):
        for p,events in [('responses',[dict(type='response.completed')]),('messages',[dict(type='message_start'),dict(type='message_stop'),dict(type='message_stop')]),('gemini',[dict(candidates=[dict(finishReason='STOP')])]*2)]:
            r={}
            for obj in events:acceptance.frame(p,r,obj)
            self.assertFalse(acceptance.sse(p,r))
        r={}
        acceptance.frame('chat',r,{},True)
        acceptance.frame('chat',r,dict(choices=[dict(finish_reason='stop')]))
        self.assertFalse(acceptance.sse('chat',r))

    def test_ledger(self):
        d=dict(id='b',mode='真实调用',protocol='chat',rows=[])
        for i,u in enumerate([dict(prompt_tokens=100,completion_tokens=10,cached_tokens=0),{},dict(prompt_tokens=0,completion_tokens=0,cached_tokens=0),{},dict(prompt_tokens=101,completion_tokens=10,cached_tokens=0)],1):
            d['rows'].append(dict(seq=i,model='x',kind='生成',status=400 if i==2 else 200,result='通过',usage=u))
        q=ledger.reconcile(d,dict(card=dict(version='t',currency='USD',input='1',cache='1',factor='1',output='1',tierAt='100',tierFactor='2'),
            csv='batch,seq,tx,type,amount,currency\nb,1,a,charge,0.00011,USD\nb,2,b,charge,0,USD\nb,3,c,charge,0,USD\nb,4,d,refund,1,USD\nb,5,e,charge,0.000222,USD'))
        self.assertEqual(q['resolved'],4)
        self.assertEqual(q['rows'][4]['tier'],'长输入')
        self.assertEqual(q['rows'][3]['state'],'仅有退款，缺原扣款')
        self.assertEqual(q['rows'][2]['fee'],'0.00000000')
        self.assertIsNone(q['rows'][1]['fee'])
        a=ledger.audit_usage(d)
        self.assertEqual((a['valid'],a['zero'],a['missing']),(2,1,1))

    def test_budget(self):
        with self.assertRaises(ValueError):limits.parse(dict(amount='10'))
        guard=limits.Guard(limits.parse(dict(amount='0.0001',currency='USD',input='1',output='1')))
        self.assertFalse(guard.reserve(dict(max_tokens=500)))
        self.assertEqual(guard.calls,0)
        async def run():
            d=make()
            group=d['group']
            active={group:True}
            async def task(report,*a,**kw):
                self.assertFalse(limits.permit(dict(max_tokens=100)))
            await limits.execute(queueing.process,group,[(d,[(d,None)])],'','',asyncio.Event(),active,lambda _:None,task,limits.parse(dict(inputs=1)))
            self.assertEqual(d['state'],'预算暂停')
            diagnosis.annotate(d)
            self.assertIsNone(d['grade']['points'])
            self.assertFalse(active)
            self.assertTrue(limits.permit({}))
        asyncio.run(run())
