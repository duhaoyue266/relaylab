from unittest import TestCase
from unittest.mock import patch
from relaylab import grade,community,automatic,transport
from test_grade import batch

class Policy(TestCase):
    def setUp(self):
        self.d=batch()
        self.d.update(policy='trust-3',check='none')
    def result(self):return grade.integrated(self.d,grade.score(self.d))
    def test_absence(self):
        g=self.result()
        self.assertEqual((g['label'],g['coverage'],g['points']),('基础合格',35,100))
        self.assertEqual([x['included'] for x in g['parts']],[False,False,True,False,True])
        for r in self.d['rows']:del r['usage']['cached_tokens']
        self.assertEqual(self.result()['label'],'基础合格')
    def test_signal(self):
        self.d.update(check='public',proof=dict(call='abstain'))
        self.assertEqual(self.result()['label'],'基础合格')
        self.d['proof']['call']='different'
        self.assertLess(self.result()['points'],80)
        self.d['proof']['call']='consistent'
        self.assertEqual(self.result()['coverage'],70)
        self.assertEqual(self.result()['label'],'合格')
        self.d.update(check='dual',proof=dict(call='mixed'))
        self.assertLess(self.result()['points'],80)
    def test_missing_does_not_hide_failure(self):
        self.d['rows'][3]['result']='协议未完成'
        self.assertLess(self.result()['points'],80)
    def test_records(self):
        self.assertEqual(len(community.REFS),18)
        r=community.match('chat','gemini-4-carbon')
        self.assertEqual(r['provider'],'google')
        self.assertIsNone(community.match('gemini','gemini-4-carbon'))
        self.assertFalse(community.match('chat','gemini-4-carbon-other'))
        self.assertEqual(community.score(r,'1 2 3')['call'],'abstain')
    def test_http(self):
        url='http://example.com:3001'
        self.assertEqual(automatic.target(url,url),url)
        with self.assertRaises(ValueError):automatic.target(url,'http://other.com')
        with self.assertRaises(transport.DestinationBlocked):transport.check_destination(url,['example.com'])
        with self.assertRaises(transport.DestinationBlocked):transport.check_destination('http://127.0.0.1',['127.0.0.1'],allow_http=True)
        with patch('socket.getaddrinfo',return_value=[(0,0,0,0,('93.184.216.34',3001))]):
            self.assertEqual(transport.check_destination(url,['example.com'],allow_http=True),'example.com')

