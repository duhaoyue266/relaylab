import unittest,time,asyncio
from unittest.mock import patch
import httpx
from relaylab import bank,calibration,enrollment,automatic,selection,transfer

class Calibration(unittest.TestCase):
    def selected(self):
        url=calibration.GOOGLE
        m='gemini-test'
        return [(m,selection.bundle(url,m,'gemini',[],{}),[selection.plan(url,m,'gemini',{})])]

    def test_origin_and_rounds(self):
        for url,n in [('https://relay.invalid',2),(calibration.GOOGLE,3),(calibration.GOOGLE,True)]:
            with self.assertRaises(ValueError):calibration.prepare(self.selected(),url,n)
        _,jobs=calibration.prepare(self.selected(),calibration.GOOGLE,2)
        self.assertEqual([d['budget'] for d,_ in jobs],[63,63])
        self.assertTrue(all(len(d['plan'])==3 for d,_ in jobs))

    def test_calibration_budget(self):
        with self.assertRaises(ValueError):calibration.prepare(self.selected(),calibration.GOOGLE,19)
        ref=dict(profile=dict(eligible=True),targetVersion='v',expiry=time.time()+3600)
        _,jobs=calibration.prepare(self.selected(),calibration.GOOGLE,19,{('gemini','gemini-test'):ref})
        self.assertEqual(sum(d['budget'] for d,_ in jobs),1197)

    def test_holdout(self):
        def rows(m,i,n):
            return [dict(id=m+str(x),version=m,answers=[bank.item(j)[2][i] for j in range(bank.SIZE)],
                         ts=100+x) for x in reversed(range(n))]
        a,b=('gemini','A'),('gemini','B')
        groups={a:rows('A',0,21),b:rows('B',1,2)}
        ref=enrollment.build(None,groups)[a]
        self.assertEqual(ref['calibration']['n'],19)
        self.assertEqual(ref['threshold'],.10)
        self.assertFalse(set(ref['parents'])&set(ref['holdIds']))
        self.assertIsNone(enrollment.build(None,groups)[b]['calibration'])
        groups[a][0]['version']='drift'
        self.assertNotIn(a,enrollment.build(None,groups))
        self.assertNotIn('profile',enrollment.build(None,groups)[b])

    def test_selection(self):
        m='gemini-4-argon'
        url='https://relay.invalid'
        self.assertEqual(selection.bundle(url,m,'gemini',[],{})['protocol'],'gemini')
        self.assertEqual(selection.bundle(url,m,'gemini',['chat'],{})['protocol'],'chat')
        refs={('gemini',m):('repeat',dict(id='g'))}
        self.assertEqual(selection.bundle(url,m,'chat',['gemini'],refs)['protocol'],'gemini')

    def test_paginated_google(self):
        def handler(req):
            self.assertEqual(req.url.host,'generativelanguage.googleapis.com')
            if 'pageToken' not in req.url.params:return httpx.Response(200,json=dict(models=['models/gemini-a'],nextPageToken='a&b'))
            self.assertEqual(req.url.params['pageToken'],'a&b')
            return httpx.Response(200,json=dict(models=['models/gemini-b']))
        client=httpx.AsyncClient
        with patch.object(httpx,'AsyncClient',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)),patch('relaylab.transport.check_destination'):
            _,models=asyncio.run(automatic.discover(calibration.GOOGLE,'fake'))
        self.assertEqual(set(models),{'gemini-a','gemini-b'})

    def test_transfer_rejects_invalid(self):
        row=dict(id='a'*16,version='b'*16,p='gemini',model='gemini-test',ts=time.time(),answers=[None]*60)
        for patching in [dict(),dict(ts=time.time()-73*3600),dict(model='gemini-../test'),dict(p='chat')]:
            with self.assertRaises(ValueError):transfer.restore(dict(row,**patching))
