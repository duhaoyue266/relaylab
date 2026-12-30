import unittest,tempfile,os,asyncio
tmp=tempfile.TemporaryDirectory()
os.environ['RELAYLAB_DATA']=tmp.name
import desk

class Desk(unittest.TestCase):
    def test_archive(self):
        if not desk.c.DEFAULT_HISTORY_SOURCE.exists():self.skipTest('history unavailable')
        desk.archive()
        data=asyncio.run(desk.reports())
        self.assertEqual(len(data),1)
        rows=data[0]['rows']
        gen=[x for x in rows if x['kind']=='生成']
        self.assertEqual([len(rows),len(gen),sum(x['status']==200 for x in gen),sum('超时' in x['result'] for x in gen),sum(x['result']=='通过' for x in gen)],[42,29,6,22,3])
    def test_stream(self):
        for p in ('chat','gemini','messages','responses'):
            for broken in [False,True]:
                d=dict(id='unit',mode='断流模拟' if broken else '离线模拟',protocol=p,models=['x'],plan=desk.planner.list_packages()[2]['tasks'],rows=[])
                asyncio.run(desk.run(d,'','',asyncio.Event()))
                self.assertEqual([r['result'] for r in d['rows']],['通过']*3+['协议未完成' if broken else '通过']+['通过']*2)
    def test_guard(self):
        async def probe():
            async with desk.httpx.AsyncClient(transport=desk.httpx.ASGITransport(app=desk.app),base_url=f'http://127.0.0.1:{desk.c.PORT}') as client:
                self.assertEqual((await client.post('/start',json={})).status_code,403)
                self.assertEqual((await client.get('/reports')).status_code,200)
        asyncio.run(probe())

def tearDownModule():
    desk.db.close()
    tmp.cleanup()
