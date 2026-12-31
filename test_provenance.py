import json,unittest,tempfile,time,asyncio
from pathlib import Path
from starlette.requests import Request
from relaylab import standards as s,access,selection,native,engine,enrollment
from test_engine import complete

def sample():
    d=complete()
    d.update(check='enroll',standard=dict(version=s.METHOD))
    for i,text in enumerate(s.PROMPTS):
        d['rows'].append(dict(task='meter',index=i,kind='验真',template=s.tag(text),version_hash='v',result='已采样',status=200,
           usage=dict(prompt_tokens=80+i*100,completion_tokens=2,total_tokens=82+i*100,cached_tokens=0)))
    return d

class Provenance(unittest.TestCase):
    def test_bank(self):
        self.assertEqual(len(s.AIG),42)
        self.assertEqual(len(s.TOKEN_BANK),8)
        self.assertEqual(s.TOKEN_BANK['responses','gpt-6-luna']['counts'],[80,257,729])
        self.assertIsNone(s.numeric('deepseek-v4-pro','messages'))
        r=selection.bundle('https://invalid.example','deepseek-v4-pro','chat',[],{})
        self.assertEqual(r['kind'],'numeric')
        self.assertGreaterEqual(r['limit'],45)
    def test_reference(self):
        d=sample()
        e=sample()
        e['id']='two'
        x=complete()
        s.plan(x,[d,e])
        self.assertEqual(x['standard']['reference']['counts'],[80,180,280])
        e['rows'][-1]['version_hash']='changed'
        s.plan(x,[d,e])
        self.assertIsNone(x['standard']['reference'])
    def test_token_offsets(self):
        d=sample()
        d['standard']['reference']={'counts':[77,177,277]}
        self.assertEqual(s.meter_summary(d)['delta'],[3,3,3])
        d['rows'][-1]['template']='incompatible'
        self.assertIsNone(s.readings(d)[-1])
    def test_sources(self):
        d=sample()
        d['rows'][0]['signals']=['Google 兼容','OpenAI 兼容','网关标记']
        self.assertIn('多类',s.provenance(d)['label'])
        self.assertIn('无法',s.provenance(d)['auth'])
    def test_numeric(self):
        d={'models':['deepseek-v4-pro'],'protocol':'chat','rows':[dict(number=2)]*24}
        self.assertEqual(s.compare_numbers(d)['call'],'abstain')
        d['rows']=[dict(number=i+1) for i in range(24)]
        self.assertEqual(s.compare_numbers(d)['count'],24)

class Login(unittest.IsolatedAsyncioTestCase):
    async def test_login(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'auth'
            path.write_text(access.make_record('dummy-password-test'))
            gate=access.Access(path,'https://test.invalid','/desk')
            async def req(page,cookie='',method='GET',origin='https://test.invalid',pwd='dummy-password-test'):
                async def receive():return dict(type='http.request',body=json.dumps(dict(username='admin',password=pwd)).encode())
                return await gate.handle(Request(dict(type='http',path=page,method=method,headers=[(b'cookie',cookie.encode()),(b'origin',origin.encode()),(b'content-length',b'64')]),receive))
            self.assertEqual((await req('/reports')).status_code,401)
            self.assertEqual((await req('/login',method='POST',origin='https://other')).status_code,403)
            self.assertEqual((await req('/login',method='POST',pwd='bad')).status_code,401)
            a=await req('/login',method='POST')
            c=a.headers['set-cookie'].split(';')[0]
            self.assertIn('HttpOnly',a.headers['set-cookie'])
            self.assertIsNone(await req('/reports',c))
            await req('/logout',c,'POST')
            self.assertEqual((await req('/reports',c)).status_code,401)
