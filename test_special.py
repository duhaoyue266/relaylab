import unittest
from relaylab import special,selection,diagnosis
from relaylab.protocols import gemini

class Specialty(unittest.TestCase):
    def test_budget(self):
        for p,m in [('chat','x'),('responses','gpt-5'),('gemini','gemini-4-argon'),('messages','claude-test')]:
            plan=special.plan(p,m)
            self.assertGreaterEqual(selection.plan('https://test.invalid',m,p,{})[0]['limit'],21+len(plan))
            d=dict(protocol=p,id='sample',models=[m],rules=dict(family='GPT'))
            builds={t['code']:special.build(d,t['code']) for t in plan}
            self.assertEqual(builds['cold'],builds['hot'])
            self.assertNotEqual(builds['hot'],builds['other'])
            self.assertEqual(builds['low'][1],builds['high'][1])
            self.assertNotEqual(builds['low'][0],builds['high'][0])
            self.assertTrue(builds['run1'][2])
            self.assertNotIn(builds['image'][1],str(builds['image'][0]).split('base64')[0])
            self.assertIn('image',builds)
            self.assertEqual('video' in builds,p=='gemini')

    def test_boundary(self):
        r=dict(status=400,diagnosis='参数校验失败',parameters=['temperature'],rangeError=True,code='tempCheck')
        self.assertTrue(special.boundary(r))
        for patch in (dict(status=500),dict(parameters=['model']),dict(rangeError=False),dict(errorCodes=['unsupported_parameter'])):
            self.assertFalse(special.boundary(dict(r,**patch)))

    def test_thought(self):
        obj=dict(candidates=[dict(finishReason='STOP',content=dict(parts=[dict(text='internal',thought=True),dict(text='OK')]))])
        self.assertEqual(gemini.parse_response(200,obj)['content'],'OK')

    def test_cache_and_caps(self):
        def evaluate(reads):
            rows=[dict(task='special',code=c,status=200,result='通过',inputCount=4608,cacheRead=x)
                  for c,x in zip(('cold','hot','other','again'),reads)]
            rows.append(dict(task='json_schema',result='JSON 无效'))
            d=dict(rows=rows,check='none')
            g=dict(parts=[dict(max=10,value=10,included=i not in (0,4),desc='') for i in range(5)],evidence={},caps=[],reasons=[],label='基础合格')
            return special.apply(d,g)
        g=evaluate([0,4500,0,4500])
        self.assertEqual(g['parts'][6]['value'],5)
        self.assertEqual(g['points'],36)
        self.assertEqual(g['label'],'不合格')
        for reads in ([0]*4,[4000]*4,[None]*4):
            self.assertFalse(evaluate(reads)['parts'][6]['included'])
        self.assertIn('缓存计量越界',evaluate([0,5500,0,4000])['caps'])

    def test_legacy(self):
        d=dict(check='none',state='已完成',protocol='chat',limit=1,rows=[dict(kind='生成',task='short_text',status=200,result='通过')],
               grade=dict(evidence={'call':'abstain'},points=94,coverage=55,parts=[dict(value=51.67)],label='基础合格',reasons=[]))
        diagnosis.annotate(d)
        self.assertIn('51.67 / 55',d['grade']['legacy'])
        self.assertEqual(d['grade']['points'],94)
