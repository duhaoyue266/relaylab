import unittest
from relaylab.grade import score

def batch():
    labels=['文本','多轮','JSON','流式增量与终态','本地工具往返（两步）','工具回执']
    return dict(mode='真实调用',state='已完成',limit=6,protocol='chat',models=['a'],rows=[
        dict(seq=i,kind='生成',model='a',case=name,result='通过',ms=100,status=200,seed=9,
             usage=dict(prompt_tokens=8,completion_tokens=2,cached_tokens=0,total_tokens=10)) for i,name in enumerate(labels)])

class Scores(unittest.TestCase):
    def test_full(self):
        self.assertEqual(score(batch())['points'],100)
    def test_boundary(self):
        d=batch()
        for x in d['rows']:x.update(ms=40000,usage={})
        self.assertEqual((score(d)['points'],score(d)['label']),(80,'合格'))
        d['rows'][0]['result']='内容不符'
        self.assertEqual(score(d)['label'],'不合格')
    def test_tool_cap(self):
        d=batch()
        d['rows'][-1]['result']='内容不符'
        self.assertGreaterEqual(score(d)['raw'],80)
        self.assertEqual(score(d)['points'],79)
    def test_partial(self):
        d=batch()
        d['state']='已停止'
        self.assertIsNone(score(d)['points'])
        d.update(state='已完成',plan=[{}])
        self.assertIsNone(score(d)['points'])
    def test_missing_model(self):
        d=batch()
        d['models'].append('b')
        self.assertEqual(score(d)['label'],'不合格')
    def test_probe_excluded(self):
        d=batch()
        d['rows'].append(dict(kind='探测'))
        self.assertEqual(score(d)['points'],100)

