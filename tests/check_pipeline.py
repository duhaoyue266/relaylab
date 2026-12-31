"""Isolated offline API boundary check. Execute as a standalone process."""
import json,asyncio,sys,tempfile,os,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
tmp=tempfile.TemporaryDirectory()
os.environ.update(RELAYLAB_DATA=tmp.name,RELAYLAB_HISTORY_SOURCE=str(Path(tmp.name)/'none'))
import desk
from relaylab import engine,automatic,native,planner,grade
import httpx

class Pipeline(unittest.TestCase):
    def test_all(self):
        async def immediate(_):pass
        async def check():
            for p in native.ROOT:
                for mode in ('离线模拟','降智模拟','掺水模拟','断流模拟'):
                    d=dict(id='isolation',date='offline',mode=mode,models=['demo-model'],plan=list(planner.list_packages()[2]['tasks']),
                           limit=6,protocol=p,check='dual',rows=[],state='运行中',version='oneclick-4')
                    engine.configure(d,'',[])
                    engine.standards.plan(d,[])
                    await desk.run(d,'','',asyncio.Event(),automatic.demo_base())
                    g=grade.integrated(d,grade.score(d))
                    self.assertEqual(len(d['rows']),81+len([t for t in d['plan'] if t['task_type']=='special']),(p,mode,d['state']))
                    self.assertEqual(g['label'],'合格' if mode=='离线模拟' else '不合格',(p,mode,g))
                    self.assertEqual(g['version'],'special-1')
                    self.assertEqual(len(g['parts']),11)
                    self.assertLessEqual(g['points'],g['coverage']+.5)
                    if mode=='离线模拟':
                        self.assertEqual([x['value'] for x in g['parts'][5:]],[5,5,6,5,4,5])
                    self.assertEqual(g['evidence']['meter']['delta'],[0,0,0])
                    self.assertEqual(g['evidence']['down'],mode=='降智模拟')
                    self.assertEqual(g['evidence']['call']=='mixed',mode=='掺水模拟')
        with patch('asyncio.sleep',immediate),patch.object(httpx.AsyncClient,'send',side_effect=AssertionError('unexpected outbound request')):
            asyncio.run(check())

    def test_reference_transport(self):
        async def run():
            d=dict(id='ref',mode='真实调用',models=['demo-x'],plan=list(planner.list_packages()[2]['tasks']),limit=6,protocol='messages',
                   check='enroll',rows=[],state='运行中',version='oneclick-4')
            url=native.ROOT['messages']
            engine.configure(d,url,[])
            calls=[]
            def handler(req):
                calls.append(req.url.host)
                return native.fixture('messages','A',model='demo-x')
            client=httpx.AsyncClient
            async def no_delay(coro,timeout):
                coro.close()
                raise TimeoutError()
            with patch.object(httpx,'AsyncClient',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)),patch('relaylab.pair.check_destination'),patch('asyncio.wait_for',no_delay):
                await automatic.inspect_batch(d,{},url,'FAKE-TEST-KEY',asyncio.Event(),desk.save,desk.consume)
            self.assertTrue(d['enrolled'])
            self.assertEqual(calls,['api.anthropic.com']*60)
            self.assertNotIn('FAKE-TEST-KEY',json.dumps(d))
        asyncio.run(run())

def tearDownModule():
    desk.db.close()
    tmp.cleanup()

if __name__=='__main__':unittest.main()

