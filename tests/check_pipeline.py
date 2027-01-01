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

    def test_depth(self):
        from relaylab import queueing,selection,depth
        async def immediate(_):pass
        async def check():
            for p in native.ROOT:
                for mode in ('离线模拟','降智模拟'):
                    url='https://relay.invalid'
                    model='demo-model'
                    opt=selection.bundle(url,model,p,[],{})
                    opt['limit']+=60
                    group,jobs=queueing.prepare([(model,opt,[(dict(kind='dual',protocol=p),automatic.demo_base())])],url,mode,[],'tool')
                    d=jobs[0][0]
                    await queueing.process(group,jobs,url,'',asyncio.Event(),{},lambda _:None,desk.run)
                    self.assertEqual(d['state'],'已完成',(p,d['rows'][-1]['result']))
                    g=grade.integrated(d,grade.score(d))
                    self.assertEqual(g['version'],'depth-1')
                    self.assertEqual(len(g['evidence']['depth']['items']),depth.STEPS,p)
                    self.assertEqual(g['evidence']['depth']['unsupported'],2 if mode=='降智模拟' else 0)
                    self.assertEqual(g['label'],'合格' if mode=='离线模拟' else '不合格',(p,mode,g['reasons']))
                    self.assertEqual(g['parts'][-1]['value'],3)
                    if mode=='离线模拟':self.assertEqual(g['points'],95,p)
        with patch('asyncio.sleep',immediate),patch.object(httpx.AsyncClient,'send',side_effect=AssertionError('unexpected network')):
            asyncio.run(check())

    def test_service(self):
        from relaylab import performance,queueing,selection
        async def immediate(_):pass
        async def check():
            for p in native.ROOT:
                url='https://relay.invalid'
                model='demo-model'
                opt=selection.bundle(url,model,p,[],{})
                group,jobs=queueing.prepare([(model,opt,[(dict(kind='none',protocol=p),None)])],url,'离线模拟',[])
                d=jobs[0][0]
                performance.configure(d,dict(ladder=True,hours=0),'测试')
                await queueing.process(group,jobs,url,'',asyncio.Event(),{},desk.save,desk.run)
                self.assertEqual(d['state'],'已完成')
                g=grade.integrated(d,grade.score(d))
                self.assertEqual(g['version'],'service-7')
                self.assertLessEqual(len(d['rows']),d['budget'])
                report=next(x for x in await desk.reports() if x['id']==d['id'])
                s=report['performance']
                self.assertEqual(s['base']['ok'],3)
                self.assertEqual([x['ok'] for x in s['levels']],[1,2,4])
        with patch('asyncio.sleep',immediate),patch.object(httpx.AsyncClient,'send',side_effect=AssertionError('unexpected network')):
            asyncio.run(check())

    def test_private_transport(self):
        from relaylab import privatebank as pb
        async def run():
            case=dict(prompt='confidential test question',rule='exact',expected='answer-927')
            ident,raw=pb.validate(dict(name='example',cases=[case]))
            desk.db.execute('insert or ignore into private_banks values(?,?)',(ident,raw))
            client=httpx.AsyncClient
            for p in native.ROOT:
                d=dict(id='bank-'+p,models=['demo'],protocol=p,mode='真实调用',state='运行中',rows=[],business=dict(id=ident,count=1),
                       plan=[dict(task_type='business',index=0,title='业务题 1',steps=1)],version='bank-test',limit=1,rules=dict(family='GPT',output=1024))
                seen=[]
                def reply(req):
                    seen.append(req.content)
                    return desk.mock(p,case['expected'],False,False,None,False)
                with patch.object(httpx,'AsyncClient',side_effect=lambda **kw:client(transport=httpx.MockTransport(reply),**kw)),patch('desk.check_destination'):
                    await desk.run(d,'https://example.test','fake',asyncio.Event())
                self.assertEqual(pb.summary(d)['score'],100,p)
                self.assertIn(case['prompt'].encode(),seen[0])
                self.assertNotIn(case['expected'].encode(),seen[0])
                self.assertNotIn(case['prompt'],json.dumps(d))
                self.assertNotIn(case['expected'],json.dumps(d))
                desk.db.execute('delete from reports where id=?',(d['id'],))
        asyncio.run(run())

    def test_google_capture(self):
        from relaylab import queueing,calibration,selection,enrollment,standards,transfer
        import sqlite3
        async def run():
            url=calibration.GOOGLE
            m='gemini-test'
            opt=selection.bundle(url,m,'gemini',[],{})
            group,jobs=calibration.prepare([(m,opt,[selection.plan(url,m,'gemini',{})])],url,2)
            calls=[]
            def handler(req):
                self.assertEqual(req.url.host,'generativelanguage.googleapis.com')
                self.assertEqual(req.headers['x-goog-api-key'],'FAKE-TEST-KEY')
                idx=len(calls)%63
                calls.append(idx)
                n=(80,257,729)[idx] if idx<3 else 18
                return httpx.Response(200,json=dict(modelVersion=m,usageMetadata=dict(promptTokenCount=n,candidatesTokenCount=1,totalTokenCount=n+1),
                    candidates=[dict(content=dict(parts=[dict(text='OK' if idx<3 else 'A')]),finishReason='STOP')]))
            client=httpx.AsyncClient
            async def no_delay(coro,timeout):
                coro.close()
                raise TimeoutError()
            with patch.object(httpx,'AsyncClient',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)),patch('desk.check_destination'),patch('relaylab.pair.check_destination'),patch('asyncio.wait_for',no_delay):
                await queueing.process(group,jobs,url,'FAKE-TEST-KEY',asyncio.Event(),{},desk.save,desk.run)
            for d,_ in jobs:
                self.assertEqual(d['state'],'已完成')
                self.assertTrue(d['enrolled'])
                self.assertEqual(standards.readings(d),[80,257,729])
                self.assertNotIn('FAKE-TEST-KEY',json.dumps(d))
            self.assertEqual(len(calls),126)
            self.assertEqual(automatic.references(desk.db)['gemini',m][0],'repeat')
            payload=transfer.pack(desk.db)
            self.assertEqual(len(payload['records']),2)
            db=sqlite3.connect(':memory:')
            db.execute('create table reports(id text primary key,data text)')
            self.assertEqual(transfer.install(db,payload),2)
            self.assertEqual(transfer.install(db,payload),0)
            self.assertIn(('gemini',m),enrollment.build(db))
            db.close()
            for report in await desk.reports():
                if report.get('captureOnly'):self.assertEqual(report['grade']['label'],'已入库')
        asyncio.run(run())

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

