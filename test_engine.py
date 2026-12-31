import asyncio,unittest,json,time,sqlite3
from relaylab import engine,enrollment,bank,secondary,grade
from test_grade import batch

def complete():
    d=batch()
    d.update(plan=[],mode='真实调用',models=['a'],check='none',id='one',date='test')
    engine.configure(d,'https://example.com',[])
    for row in d['rows']:
        row['task']='stream' if row['seq']==3 else 'base'
    for i in range(12):
        d['rows'].append(dict(d['rows'][0],task='ability',index=i,seq=i+7))
    return d

class Engine(unittest.TestCase):
    def test_questions(self):
        for i in range(12):
            t,a=engine.question(i,33)
            self.assertEqual((t,a),engine.question(i,33))
            self.assertTrue(t and a)
        self.assertEqual(len(secondary.DATA),8)
    def test_scoped(self):
        d=complete()
        self.assertEqual(engine.grade(d)['label'],'基础合格')
        d.update(check='dual',proof=dict(call='mixed'))
        self.assertLess(engine.grade(d)['points'],80)
        d['proof']['call']='consistent'
        self.assertEqual(engine.grade(d)['points'],100)
        self.assertEqual(engine.grade(d)['coverage'],90)
        d['settlements']=[dict(status='有差额')]
        self.assertEqual(engine.grade(d)['points'],79)
    def test_single_is_not_mixing(self):
        d=complete()
        d.update(check='public',proof={'call':'consistent'})
        result=engine.grade(d)
        self.assertEqual(result['coverage'],75)
        self.assertEqual(result['label'],'基础合格')
        self.assertIn('双参考',result['evidence']['route'])

    def test_direct_and_cloud(self):
        self.assertEqual(engine.direct('https://sample.openai.azure.com'),'Azure OpenAI')
        self.assertIsNone(engine.direct('https://sample.openai.azure.com.example.net'))
        self.assertIsNone(engine.direct('http://api.openai.com'))
        self.assertEqual(engine.direct('https://bedrock-runtime.us-west-2.amazonaws.com'),'AWS Bedrock')
    def test_drop(self):
        d=complete()
        engine.configure(dict(batch(),plan=[],id='next',check='none'),'https://another.example', [d])
        for r in d['rows'][-3:]:r['result']='内容不符'
        self.assertFalse(engine.evidence(d)['down'])
        d['baseline']=dict(passed=[True]*12,source='测试')
        self.assertTrue(engine.evidence(d)['down'])
        d['rows'][-1]['result']='响应后超时'
        self.assertFalse(engine.evidence(d)['down'])
    def test_scope_and_sources(self):
        d=complete()
        nextd=dict(batch(),plan=[],check='none')
        engine.configure(nextd,'https://other.example',[d])
        self.assertIsNone(nextd['baseline'])
        engine.configure(nextd,'https://example.com',[d])
        self.assertEqual(nextd['baseline']['id'],'one')
        self.assertIsNone(engine.direct('https://api.openai.com.invalid'))
        self.assertEqual(engine.direct('https://api.openai.com'),'OpenAI')
        for i in range(2):d['rows'][i]['version_hash']=str(i)
        self.assertLess(engine.grade(d)['points'],80)
    def test_enrollment(self):
        from contextlib import closing
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('create table reports(data)')
            for model,answer in [('a',0),('b',1)]:
                for j in range(2):
                    d=dict(check='enroll',bankDigest=bank.DIGEST,epoch=time.time(),protocol='chat',models=[model],
                    id=model+str(j),mode='真实调用',state='已完成',rows=[dict(kind='验真',seed=s,valid=True,pair=i+1,
                    returned_hash=model,choice=bank.item(i)[2][answer]) for i,s in enumerate(enrollment.seeds('chat'))])
                    db.execute('insert into reports values(?)',(json.dumps(d),))
            self.assertEqual(len(enrollment.build(db)),2)
            db.execute('delete from reports where rowid=1')
            self.assertTrue(all('stable' in v for v in enrollment.build(db).values()))

