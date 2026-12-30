import unittest,json
import httpx
from relaylab import diagnosis,selection,queueing,automatic,engine

class Delivery(unittest.IsolatedAsyncioTestCase):
    def test_argon(self):
        d=dict(check='none',protocol='gemini',state='安全暂停',limit=18,rows=[dict(kind='生成',result='HTTP 500',status=500)]*3)
        diagnosis.annotate(d)
        self.assertIsNone(d['grade']['points'])
        self.assertEqual(d['grade']['label'],'测评未完成')
        self.assertEqual(d['unexecuted'],15)
        self.assertIn('HTTP 500 × 3',d['diagnostics'][0])
        self.assertNotIn('工具',str(d['grade']))
    def test_candidates(self):
        self.assertEqual(selection.candidates('https://relay.invalid','gemini-4-argon','gemini',[]),['gemini','chat'])
        self.assertEqual(selection.candidates('https://relay.invalid','claude-test','chat',[]),['chat','messages'])
        self.assertEqual(selection.declared({'supported_endpoints':[{'path':'/v1/responses'},'chat-completions']}),['responses','chat'])
        self.assertEqual(selection.candidates('https://api.anthropic.com','claude-test','messages',[]),['messages'])
    async def test_redaction(self):
        r={'status':500,'result':'HTTP 500'}
        await diagnosis.error_info(httpx.Response(500,json={'error':{'type':'new_api_error','message':'no available channel secret-value user@private.example'}}),r)
        self.assertNotIn('secret-value',json.dumps(r))
        self.assertIn('无可用渠道',r['diagnosis'])
        self.assertTrue(diagnosis.fallback(r))
    def test_do_not_replay(self):
        for status in (401,403,429,302,408,504):
            self.assertFalse(diagnosis.fallback(dict(status=status,result='HTTP '+str(status))))
        self.assertFalse(diagnosis.fallback(dict(status=200,result='响应后超时',networkTimeout=True)))
    async def test_group(self):
        import asyncio
        selected=[]
        url='https://test.invalid'
        for name in ('gemini-a','gemini-b'):
            opt=selection.bundle(url,name,'gemini',[],{})
            selected.append((name,opt,[(q,{}) for q in opt['plans']]))
        group,jobs=queueing.prepare(selected,url,'离线模拟',[])
        actual=[]
        async def runner(d,url,key,event,base,stage):
            actual.append((d['models'][0],d['protocol'],stage))
            if stage=='rest':
                d['state']='已完成'
                return
            code=200 if d['models'][0]=='gemini-b' and d['protocol']=='chat' else 500
            d['rows'].append(dict(status=code,result='通过' if code==200 else 'HTTP 500',kind='生成'))
        active={group:True}
        await queueing.process(group,jobs,url,'',asyncio.Event(),active,lambda d:None,runner)
        self.assertEqual(jobs[0][0]['state'],'安全暂停')
        self.assertEqual(jobs[1][0]['state'],'已完成')
        self.assertTrue(jobs[1][0]['switched'])
        self.assertEqual(len(actual),5)
        self.assertFalse(active)
