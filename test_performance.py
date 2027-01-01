import asyncio,json,unittest
from unittest.mock import patch
from relaylab import performance as perf,diagnosis,limits,selection,queueing

def choose(url):
    model='gemini-demo'
    return [(model,selection.bundle(url,model,'gemini',[],{}),[selection.plan(url,model,'gemini',{})])]

def setup():
    url='https://a.example'
    d=queueing.prepare(choose(url),url,'真实调用',[])[1][0][0]
    perf.configure(d,dict(hours=6,ladder=True),'A')
    return d

class Performance(unittest.IsolatedAsyncioTestCase):
    async def test_ramps(self):
        for code,retry,count,peak in [(200,0,7,4),(429,14,4,2),(429,600,3,2),(401,10,3,2),(503,1,3,2)]:
            d=setup()
            running=concurrent=0
            waits=[]
            async def request(client,url,key,r,*args):
                nonlocal running,concurrent
                running+=1
                concurrent=max(concurrent,running)
                await asyncio.sleep(0)
                status=code if r['level']==2 else 200
                r.update(status=status,result='通过' if status==200 else '错误',ms=120,ttft=20)
                if status!=200:r.update(retryAfter=retry,diagnosis=diagnosis.category(status))
                running-=1
            async def wait(e,n):waits.append(n);return False
            with patch.object(perf,'request',request),patch.object(perf,'wait',wait),patch.object(perf.transport,'check_destination'):
                await perf.ladder(d,'https://a.example','fake',asyncio.Event(),lambda _:None,None,None)
            self.assertEqual(len(d['rows']),count)
            self.assertEqual(concurrent,peak)
            if code==429 and retry==14:
                self.assertIn(14,waits)
                self.assertEqual(d['perf']['recovery'],'单次恢复成功')
            self.assertEqual([r['seq'] for r in d['rows']],list(range(1,count+1)))

    async def test_first_limit(self):
        d=setup()
        stages=[]
        async def run(d,url,key,event,base,stage):
            stages.append(stage)
            if stage=='probe':
                d['rows'].append(dict(kind='生成',result='HTTP 429',status=429,diagnosis='限流',retryAfter=60))
            if stage=='recovery':
                await perf.ladder(d,url,key,event,lambda _:None,None,None)
        async def request(client,url,key,r,*a):
            self.assertEqual(r['level'],0)
            r.update(result='通过',status=200,ms=90)
        async def wait(event,n):self.assertEqual(n,60);return False
        with patch.object(perf,'request',request),patch.object(perf,'wait',wait),patch.object(perf.transport,'check_destination'):
            await queueing.process(d['group'],[(d,[(d,None)])],'https://a.example','fake',asyncio.Event(),{},lambda _:None,run)
        self.assertEqual(stages,['probe','recovery'])
        self.assertEqual(d['state'],'安全暂停')
        self.assertEqual(d['perf']['recovery'],'单次恢复成功')

    async def test_monitor(self):
        d=setup()
        w=perf.planned(d)
        self.assertEqual(w['limit'],21)
        w.update(interval=0,cycles=3)
        active={}
        async def request(client,url,key,r,packet,*args,**kwargs):
            r.update(result='通过',ms=100,ttft=10,status=200,usage=dict(promptTokenCount=4608,candidatesTokenCount=1,
                cachedContentTokenCount=4480 if r['part']==2 else 0))
        async def wait(e,n):return False
        with patch.object(perf,'request',request),patch.object(perf,'wait',wait),patch.object(perf.transport,'check_destination'):
            await perf.monitor(w,'https://a.example','fake',asyncio.Event(),active,None,lambda _:None)
        self.assertFalse(active)
        s=perf.series_summary(w)
        self.assertEqual((s['samples'],s['eligible'],s['hits']),(3,3,3))
        self.assertNotIn('fake',json.dumps(w))
        del w['rows'][2]['usage']['cachedContentTokenCount']
        self.assertEqual(perf.series_summary(w)['eligible'],2)
        w['rows'][1]['usage']['cachedContentTokenCount']=4400
        self.assertEqual(perf.series_summary(w)['hits'],2)

    async def test_paired(self):
        url='https://a.example'
        b='https://b.example'
        q=dict(currency='USD',input='2',output='4')
        x=dict(key='secretA',quote=q,peers=[dict(key='secretB',ticket='t',quote=q)])
        group,jobs,routes=perf.prepare(x,url,choose(url),[],lambda z:(b,choose(b)),'auto',{})
        seen=[]
        async def runner(d,u,key,event,base,stage):
            if stage=='probe':
                d['rows'].append(dict(result='通过',status=200,kind='生成'))
                seen.append((u,key))
            else:d['state']='已完成'
        async def quick(coro,t):coro.close();raise TimeoutError()
        with patch('asyncio.wait_for',quick):
            await queueing.process(group,jobs,routes,None,asyncio.Event(),{},lambda _:None,runner)
        self.assertEqual(seen,[(url,'secretA'),(b,'secretB')])
        reports=[d for d,_ in jobs]
        self.assertNotIn('secret',json.dumps(reports))
        for d in reports:
            d['grade']=dict(points=80,coverage=95,parts=[],label='待复核')
            d['performance']=perf.summarize(d)
        perf.compare(reports)
        self.assertEqual(reports[0]['comparison']['items'][0]['price'],.004)
        self.assertTrue(reports[0]['comparison']['ranked'])
        self.assertEqual(reports[0]['comparison']['items'][0]['index'],82)
        reports[1]['protocol']='chat'
        perf.compare(reports)
        self.assertFalse(reports[1]['comparison']['ranked'])
        x['peers'][0]['key']='secretA'
        with self.assertRaises(ValueError):perf.prepare(x,url,choose(url),[],lambda z:(b,choose(b)),'auto',{})

    def test_budget(self):
        d=setup()
        w=perf.planned(d)
        guard=limits.Guard(limits.parse(dict(inputs=123)))
        t=limits.current.set(guard)
        try:
            self.assertFalse(perf.reserve_series(d,w))
            self.assertEqual(guard.calls,0)
            guard.cfg['inputs']=2000000
            self.assertTrue(perf.reserve_series(d,w))
            self.assertEqual(guard.calls,21)
        finally:limits.current.reset(t)
        for h in (1,25,-1,True):
            with self.assertRaises(ValueError):perf.options(dict(hours=h,authorized=True))
        with self.assertRaises(ValueError):perf.options(dict(ladder=True))

    def test_cache_tail(self):
        for p in ('chat','messages','responses','gemini'):
            d=setup()
            d['protocol']=p
            w=perf.planned(d)
            _,a,b=perf.packets(w,0)
            self.assertNotEqual(a[2],b[2])
            self.assertEqual(json.dumps(a[1]).replace('Return A only.', 'Return B only.'),json.dumps(b[1]))
            self.assertNotEqual(a[1],b[1])
            self.assertNotEqual(a[1],list(perf.packets(w,1))[1][1])

    def test_speed(self):
        r=dict(result='通过',stream=True,ms=2000,usage=dict(prompt_tokens=12,completion_tokens=100,total_tokens=112,cached_tokens=0))
        perf.speed(r,'chat')
        self.assertEqual(r.pop('outputPerSec'),50)
        r['usage']['total_tokens']=1
        perf.speed(r,'chat')
        self.assertNotIn('outputPerSec',r)

    def test_scoring(self):
        d=setup()
        d['series']=dict(samples=6,onTime=2,hits=1,eligible=4)
        g=dict(parts=[dict(value=5,desc='',included=True,max=5) for _ in range(11)],reasons=[],caps=[],label='合格')
        perf.score(d,g)
        self.assertLess(g['parts'][10]['value'],5)
        self.assertEqual(g['parts'][6]['value'],3.5)
        self.assertTrue(g['caps'])
