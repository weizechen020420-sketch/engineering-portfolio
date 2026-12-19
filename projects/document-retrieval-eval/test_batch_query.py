import unittest
from unittest.mock import patch
from batch_query import Batch
import retrieval as r
from procedures import HELD_OUT

class BatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service=Batch()

    def test_call_count(self):
        with patch.object(r,'choose_gate',wraps=r.choose_gate) as chosen:
            batch=Batch()
            batch.many(['invoice']*10)
            self.assertEqual(chosen.call_count,1)

    def test_no_staff_carryover(self):
        query='运营面板的订单导出会问我要工单号吗'
        self.assertEqual(self.service.inspect(query,role='staff')['status'],'cited')
        self.assertIsNone(self.service.inspect(query,role='public')['evidence'])

    def test_historical(self):
        query='Can I filter dates before the bulk order export?'
        self.assertEqual(self.service.inspect(query,'2026-07-31')['evidence']['citation'],'export/v1/download')
        self.assertEqual(self.service.inspect(query,'2026-08-01')['status'],'review')

    def test_line_numbers_and_duplicates(self):
        a=self.service.many(['','发票','  ','发票'])
        self.assertEqual([x['line'] for x in a],[2,4])
        self.assertEqual(a[0]['evidence'],a[1]['evidence'])

    def test_empty_too_long(self):
        for data in [[],[' '],['x'*2001]]:
            with self.assertRaises(ValueError):self.service.many(data)

    def test_date(self):
        for d in ['2026-02-29','2026-1-3','20260101',None]:
            with self.assertRaises(ValueError):self.service.inspect('发票',d)

    def test_untrusted_role(self):
        with self.assertRaises(ValueError):self.service.inspect('取件',role='admin')
        self.assertEqual(self.service.many(['staff\\t发票'])[0]['role'],'public')

    def test_old_decisions(self):
        import json
        from pathlib import Path
        saved=json.loads(Path(__file__).with_name('results.json').read_text(encoding='utf-8'))
        old={x['id']:x['citation'] for x in saved['methods']['multilingual']['decisions']}
        for q in HELD_OUT:
            ans=self.service.inspect(q.text,q.date,q.role)
            self.assertEqual((ans['evidence'] or {}).get('citation'),old[q.id])

    def test_revised_scope(self):
        for q in ['Is a tax receipt valid as proof of residence?', 'Can my friend use my pickup code if we have different surnames?',
                  '请解释把取货码交给陌生人的规则。','How do I use the tax receipt to confirm citizenship?','发票可以作居住证明吗？','能把提货码转发给同事吗？']:
            self.assertIsNotNone(self.service.inspect(q)['evidence'])
            self.assertIsNone(self.service.inspect(q,check_scope=True)['evidence'])

    def test_keep_download(self):
        for q in ['Can I download my tax receipt again?','账单中心还能再打印已经开的发票吗','到取货站还要出示哪种提货码']:
            self.assertIsNotNone(self.service.inspect(q,check_scope=True)['evidence'])

    def test_only_withdraw(self):
        for q in r.CALIBRATION+HELD_OUT:
            p=self.service.inspect(q.text,q.date,q.role)
            a=self.service.inspect(q.text,q.date,q.role,check_scope=True)
            self.assertTrue(p==a or (not a['evidence'] and a['status']=='review'))

    def test_family_and_proxy_requests(self):
        for question in ('Can my son use my pickup code?',
                         'Can my mother collect the parcel with my pickup code?',
                         'Can someone use my pickup code?'):
            with self.subTest(question=question):
                self.assertEqual(self.service.inspect(question)['status'], 'cited')
                answer = self.service.inspect(question, check_scope=True)
                self.assertEqual(answer['status'], 'review')
                self.assertIsNone(answer['evidence'])

    def test_residence_claim(self):
        question = '这张发票能证明我住在这里吗？'
        self.assertEqual(self.service.inspect(question)['status'], 'cited')
        self.assertIsNone(self.service.inspect(question, check_scope=True)['evidence'])

    def test_non_text_line(self):
        with self.assertRaisesRegex(ValueError, 'line 2: expected text'):
            self.service.many(['发票', None])

    def test_code_paragraph_cannot_answer_holding_time(self):
        question = 'How long do I have to pick up my package at the station?'
        self.assertEqual(self.service.inspect(question)['evidence']['citation'], 'pickup/v1/code')
        self.assertIsNone(self.service.inspect(question, check_scope=True)['evidence'])
        supported = 'For how many days is a pickup order held at the station?'
        self.assertEqual(self.service.inspect(supported, check_scope=True)['evidence']['citation'],
                         'pickup/v1/expiry')
