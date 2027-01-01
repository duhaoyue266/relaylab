import unittest
from fastapi import HTTPException
from relaylab import expectations as e

class Expected(unittest.TestCase):
    def test_config(self):
        a=dict(models=['google/gemini-4-argon'])
        b=dict(models=['claude-sonnet'])
        jobs=[(a,[]),(b,[])]
        e.apply(jobs,{a['models'][0]:'google',b['models'][0]:'bedrock'})
        self.assertEqual([a['expectedChannel'],b['expectedChannel']],['google','bedrock'])
        for value in ([],{'wrong':'studio'},{a['models'][0]:'azure'},{b['models'][0]:'studio'}):
            with self.assertRaises(HTTPException):e.apply(jobs,value)
    def test_observations(self):
        r=dict(status=200,result='通过')
        d=dict(models=['gemini-4-carbon'],mode='真实调用',rows=[r],expectedChannel='studio')
        self.assertEqual(e.compare(d)['label'],'待核实')
        e.observe(r,dict(usageMetadata=dict(trafficType='ON_DEMAND')))
        self.assertEqual(e.compare(d)['label'],'线索有差异')
        d['expectedChannel']='google'
        self.assertEqual(e.compare(d)['label'],'线索相符')
        d['origin']='Gemini Developer API'
        self.assertEqual(e.compare(d)['label'],'入口相符')
        d['expectedChannel']='vertex'
        self.assertEqual(e.compare(d)['label'],'入口不符')
        r['status']=500
        self.assertEqual(e.compare(d)['label'],'待核实')
        self.assertEqual(e.compare(d)['signals'],0)
    def test_no_untrusted_text(self):
        row={}
        e.observe(row,dict(usageMetadata=dict(trafficType='secret')))
        self.assertFalse(row)
