import hashlib
from pathlib import Path
from contextlib import closing
from tempfile import TemporaryDirectory
from unittest import TestCase
from batch_audit import Window,connect,reconcile
from compare_runs import compare_saved
from replay_diff import play

FIX=Path(__file__).resolve().parents[1]/'fixtures'
class Deltas(TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path=Path(root.name)/'审计 # 记录.db'
        self.orders=FIX/'orders.window.csv'
        self.settle=FIX/'settlements.window.csv'
        self.early=self.run_at(0)
        self.late=self.run_at(12)

    def run_at(self,hour,start='2026-10-01T00:00:00Z'):
        with closing(connect(self.path)) as db:
            w=Window.parse(start,'2026-11-01T00:00:00Z',f'2026-11-01T{hour:02d}:00:00Z')
            return reconcile(db,self.orders,self.settle,w)['run_id']

    def delta(self,**opts):
        return compare_saved(self.path,self.early,self.late,**opts)

    def replacement(self,key,rows):
        f=self.path.parent/(key+'.csv')
        head=getattr(self,key).read_text().splitlines()[0]
        f.write_text(head+'\n'+'\n'.join(rows)+'\n')
        setattr(self,key,f)

    def test_late(self):
        d=self.delta()
        self.assertEqual(d['resolved_orders'],['LATE'])
        self.assertEqual(d['pair_counts'],{'resolved':1,'unchanged':1})
        r=d['records'][0]
        self.assertEqual(r['before']['observed_captured'],0)
        self.assertEqual(r['after']['observed_captured'],8500)
        self.assertEqual(r['after']['source_event_ids']['settlements'],['settle-1'])

    def test_db_read_only(self):
        a=hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.delta()
        self.assertEqual(a,hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_missing_database(self):
        p=self.path.with_suffix('.missing')
        with self.assertRaises(OSError):compare_saved(p,self.early,self.late)
        self.assertFalse(p.exists())

    def test_order_view(self):
        self.assertEqual(self.delta(include_unchanged=True,order='PAST-REFUND')['records'][0]['currency'],'HKD')
        with self.assertRaises(ValueError):self.delta(order='NEXT')

    def test_unknown_id(self):
        self.late='missing'
        with self.assertRaises(ValueError):self.delta()

    def test_wrong_period(self):
        self.late=self.run_at(12,'2026-10-02T00:00:00Z')
        with self.assertRaises(ValueError):self.delta()

    def test_identical_or_reverse(self):
        for a,b in [(self.late,self.early),(self.early,self.early)]:
            with self.assertRaises(ValueError):compare_saved(self.path,a,b)

    def test_old_record_missing(self):
        self.replacement('orders',[])
        self.replacement('settle',[])
        self.late=self.run_at(12)
        d=self.delta()
        self.assertEqual(d['pair_counts'],{'disappeared':2})
        self.assertEqual(d['resolved_orders'],[])
        self.assertEqual(set(d['changed_sources']),{'orders','settlements'})

    def test_excluded_only(self):
        self.replacement('settle',[])
        self.replacement('orders',['x,LATE,USD,capture,-10,2026-10-02T00:00:00Z,2026-10-02T00:00:00Z'])
        self.late=self.run_at(12)
        self.assertEqual(self.delta(order='LATE')['pair_counts'],{'excluded':1})

    def test_persistent_and_new(self):
        self.replacement('settle',[])
        self.late=self.run_at(12)
        self.assertEqual(self.delta()['pair_counts'],{'new_issue':1,'persistent':1})

    def test_new_currency_prevents_full_resolution(self):
        rows=self.orders.read_text().splitlines()[1:]
        rows.append('x,LATE,GBP,capture,95,2026-10-02T00:00:00Z,2026-10-02T00:00:00Z')
        self.replacement('orders',rows)
        self.late=self.run_at(12)
        self.assertEqual(self.delta()['resolved_orders'],[])
        self.assertEqual(self.delta()['review_order_count'],1)

    def test_saved_report_corruption(self):
        with closing(connect(self.path)) as db,db:
            db.execute("UPDATE audit_runs SET report='{}' WHERE run_id=?",(self.late,))
        with self.assertRaisesRegex(ValueError,'staged rows'):self.delta()

    def test_manifest_corruption(self):
        with closing(connect(self.path)) as db,db:
            db.execute("UPDATE audit_runs SET manifest='{}' WHERE run_id=?",(self.late,))
        with self.assertRaisesRegex(ValueError,'identity'):self.delta()

    def test_seeded(self):
        self.assertEqual(play(200)['resolved_late_orders'],10)

    def test_new_order_with_only_bad_rows_is_reviewable(self):
        rows = self.orders.read_text().splitlines()[1:]
        stamp = '2026-10-02T00:00:00Z'
        rows.extend(f'{x},ONLYBAD,EUR,capture,-20,{stamp},{stamp}' for x in ('x', 'y'))
        self.replacement('orders', rows)
        self.late = self.run_at(12)
        result = self.delta()
        self.assertEqual(result['review_order_count'], 1)
        self.assertEqual(result['excluded_only_orders'], ['ONLYBAD'])
        selected = self.delta(order='ONLYBAD')
        self.assertEqual(selected['issue_counts'], [{}, {'invalid_row': 2}])
        self.assertEqual(selected['pair_counts'], {})
        self.assertEqual(selected['resolved_orders'], [])

    def test_order_view_filters_issue_counts(self):
        self.assertEqual(self.delta(order='PAST-REFUND')['issue_counts'], [{}, {}])
        self.assertEqual(self.delta(order='LATE')['issue_counts'], [{}, {'duplicate_row': 1}])
        self.assertEqual(self.delta()['review_order_count'], 0)

    def test_missing_order_id_stays_a_row_issue(self):
        rows = self.orders.read_text().splitlines()[1:]
        rows.append('x,,EUR,capture,20,2026-10-02T00:00:00Z,2026-10-02T00:00:00Z')
        self.replacement('orders', rows)
        self.late = self.run_at(12)
        result = self.delta()
        self.assertEqual(result['issue_counts'][1]['invalid_row'], 1)
        self.assertEqual(result['review_order_count'], 0)
        self.assertEqual(result['excluded_only_orders'], [])
