import copy,unittest,json
from relaylab import depth,native,workflow
from test_stage5 import make

class Depth(unittest.TestCase):
    def test_bank(self):
        for i in range(17):
            texts=set()
            for seed in range(10):
                pair=depth.question(seed,i)
                self.assertEqual(pair,depth.question(seed,i))
                self.assertTrue(pair[1])
                texts.add(pair[0])
            self.assertGreater(len(texts),6)
        for seed in range(30):
            self.assertEqual(len({depth.question(seed,i)[1] for i in (14,15,16)}),1)
        self.assertTrue(all(depth.question(0,i)[1]=='UNKNOWN' for i in (11,12,13)))

    def test_material(self):
        d=make()
        row=dict(index=11)
        out=dict(terminal_state='STOP',content='37@111')
        self.assertEqual(depth.mark(d,row,out,'UNKNOWN'),'无依据给出数值')
        self.assertTrue(row['unsupportedAnswer'])
        row=dict(index=12)
        self.assertEqual(depth.mark(d,row,dict(out,content='不知道'),'UNKNOWN'),'未按要求拒答')
        self.assertFalse(row['unsupportedAnswer'])
        row=dict(index=16,usage=dict(promptTokenCount=1500,candidatesTokenCount=1))
        self.assertEqual(depth.mark(d,row,out,'37@111'),'长度证据不足')
        self.assertFalse(row.get('assessed'))

    def test_tools(self):
        for p in native.ROOT:
            d=make('tool')
            d['protocol']=p
            body=workflow.build(d)[0]['body']
            ids,values=workflow.values(d)
            self.assertNotIn(ids[2],json.dumps(body))
            for step in (0,1):
                obj=workflow.fixture(d,step)
                self.assertEqual(workflow.advance(d,{},obj,body,step),'通过')
                self.assertIn(ids[2],json.dumps(body))
            self.assertIn(str(values[1]),json.dumps(body))

    def test_tool_rejection(self):
        d=make()
        for failure in ('name','args','id'):
            body=workflow.build(d)[0]['body']
            raw=workflow.fixture(d,0)
            parts=raw['candidates'][0]['content']['parts']
            parts[0]['functionCall'][failure]='other' if failure=='name' else parts[1]['functionCall'][failure]
            before=copy.deepcopy(body)
            self.assertNotEqual(workflow.advance(d,{},raw,body,0),'通过')
            self.assertEqual(before,body)

    def test_history(self):
        d=make()
        def point(t,n):
            doc=copy.deepcopy(d)
            doc.update(state='已完成',epoch=t,id=str(t),rows=[dict(task='ability',index=i,status=200,question_hash=str(i),
                         result='通过' if i<n else '内容不符') for i in range(12)])
            return doc
        prior=[point(1,12),point(2,11)]
        now=point(3,8)
        depth.setup(now,prior)
        self.assertFalse(depth.trend(now)['alert'])
        prior.append(now)
        cur=point(4,7)
        depth.setup(cur,prior)
        self.assertTrue(depth.trend(cur)['alert'])
        cur['rows'][0]['question_hash']='new'
        self.assertFalse(depth.trend(cur)['alert'])
        cur['rows'][0]['status']=500
        self.assertEqual(depth.trend(cur)['points'],[])
        cur=point(5,6)
        cur['channel']='elsewhere'
        depth.setup(cur,prior)
        self.assertEqual(len(depth.trend(cur)['points']),1)

    def test_skips(self):
        d=make('text',dict(context=4000))
        tests=[t['index'] for t in d['plan'] if t['task_type']=='depth']
        self.assertEqual(tests,list(range(15)))
