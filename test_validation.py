import unittest,json,sqlite3,time
from relaylab import bank,validation as v,enrollment,transfer,calibration,selection,engine,mixing,routing
from test_stage5 import make

class Validation(unittest.TestCase):
    def test_confusion(self):
        rows=[dict(label=l,call=c) for l,c in [('same','consistent'),('same','mixed'),('same','abstain'),
             ('mixed','consistent'),('mixed','abstain'),('different','mixed'),('different','different'),('config','mixed')]]
        m=v.metrics(rows)
        self.assertEqual(m['fp']['rate'],.5)
        self.assertEqual(m['fn']['k'],1)
        self.assertEqual(m['fn']['n'],3)
        self.assertEqual(m['undetected']['rate'],.5)
        self.assertEqual(m['accuracy']['rate'],.4)
        self.assertEqual(m['excluded'],1)
        self.assertIsNone(v.metrics([])['fn']['rate'])

    def test_holdout(self):
        url=calibration.GOOGLE
        models=['gemini-a','gemini-b']
        sel=[(m,selection.bundle(url,m,'gemini',[],{}),[selection.plan(url,m,'gemini',{})]) for m in models]
        _,jobs=calibration.prepare(sel,url,3)
        self.assertEqual([bool(d.get('reservedBlind')) for d,_ in jobs],[False]*4+[True]*2)
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table reports(id text primary key,data text)')
        for i,(d,_) in enumerate(jobs):
            d.update(epoch=time.time()-120+i,state='已完成',enrolled=True,bankDigest=bank.DIGEST,
               rows=[dict(kind='验真',pair=j+1,seed=s,valid=True,returned_hash=str(i%2)*16,
                          choice=bank.item(j)[2][i%2]) for j,s in enumerate(enrollment.seeds('gemini'))])
            db.execute('insert into reports values(?,?)',(d['id'],json.dumps(d)))
        self.assertEqual(sum(map(len,enrollment.collect(db).values())),4)
        self.assertEqual(v.inventory(db)[0]['reserved'],1)
        with self.assertRaises(ValueError):v.replay(enrollment.collect(db),'gemini',*models)
        result=v.replay(enrollment.collect(db,True),'gemini',*models)
        self.assertEqual(result['pairs'],1)
        self.assertEqual(result['metrics']['n'],22)
        self.assertEqual(result['metrics']['fp']['k'],0)
        self.assertEqual(result['metrics']['replacementMiss']['k'],0)
        self.assertFalse(result['calibrated'])
        pack=transfer.pack(db)
        self.assertEqual(sum(r['reserved'] for r in pack['records']),2)
        self.assertEqual(transfer.install(db,pack),0)
        self.assertEqual(result,v.replay(enrollment.collect(db,True),'gemini',*models))

    def test_manual_pair(self):
        d=make()
        d.update(state='已完成',grade=dict(points=88,label='合格',version='v1',parts=[]))
        x=dict(at=int(d['epoch']),external=28,matched=True)
        r=v.record(d,x)
        self.assertEqual(v.cross([r])['bias'],60)
        self.assertEqual(v.cross([r])['agreement']['rate'],0)
        self.assertFalse(v.calibrate([r]))
        for patch in [dict(matched=False),dict(at=x['at']-3700),dict(truth='pass'),dict(external=105)]:
            with self.assertRaises(ValueError):v.record(d,dict(x,**patch))
        with self.assertRaises(ValueError):v.record(dict(d,mode='离线模拟'),x)

    def test_weight_holdout(self):
        data=[dict(channel=str(n),cohort='t',decision='合格' if k else '不合格',points=90 if k else 60,
            truth='pass' if k else 'fail',eligible=True,capped=False,parts=[dict(name='业务交付',max=100,value=90 if k else 60)])
            for n in range(100) for k in (0,1)]
        self.assertIsNone(v.calibrate(data[:6])[0]['candidate'])
        a=v.calibrate(data)[0]
        self.assertEqual(a['current']['balanced'],1)
        self.assertFalse(a['improved'])
        self.assertEqual(a['train']+a['test'],200)

    def test_no_uncalibrated_alarm(self):
        d=make()
        d.update(check='dual',proof=dict(call='different',calibrated=False))
        self.assertEqual(engine.evidence(d)['call'],'abstain')
        d['proof']['calibrated']=True
        self.assertEqual(engine.evidence(d)['call'],'different')

    def test_sealed(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table route_projects(data)')
        vals=[None]*60
        b=dict(id='x',role='blind',rows=[],salt='salt',prediction=dict(call='consistent'),label='same')
        b['seal']=mixing.digest(['salt','v','x',b['prediction'],vals])
        p=dict(id='t',live=True,frozen='v',protocol='chat',a='a',b='b',batches=[b,dict(b,seal='fake'),dict(b,label=None)])
        for flag in (True,False):db.execute('insert into route_projects values(?)',(json.dumps(dict(p,live=flag)),))
        result=v.live_blinds(db)
        self.assertEqual(len(result),1)
        self.assertEqual((result[0]['metrics']['n'],result[0]['invalid'],result[0]['pending']),(1,1,1))
