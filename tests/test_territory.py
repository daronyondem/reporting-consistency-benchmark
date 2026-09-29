"""Correctness tests with hand-calculated answers, conservation, and reproducibility."""

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from territory_data import generate, oracle, query, rows, verify_files, normalize
from run_feasibility import classify, percentile, summarize


class TerritoryTest(unittest.TestCase):
    def test_freshness_classification_does_not_count_unaffected_reports(self):
        self.assertEqual(classify([[1]], [[1]], [[1]]), 'invariant')
        self.assertEqual(classify([[1]], [[1]], [[2]]), 'old')
        self.assertEqual(classify([[2]], [[1]], [[2]]), 'new')
        self.assertEqual(classify([[3]], [[1]], [[2]]), 'other')
        self.assertEqual(percentile([4, 1, 3, 2], .5), 2)
        self.assertEqual(percentile([4, 1, 3, 2], .95), 4)

    def test_freshness_bound_waits_for_both_out_of_order_completions(self):
        requests = []
        for start, end in [(21, 25), (22.5, 23)]:
            requests.append({'status':'ok', 'family':'territory_totals', 'scheduled_seconds':start,
                             'actual_start_seconds':start, 'completed_seconds':end,
                             'response_seconds':end-start, 'response_from_schedule_seconds':end-start,
                             'scheduler_delay_seconds':0, 'classification':'new'})
        summary = summarize(requests, {'submitted_seconds':20})
        self.assertEqual(summary['two_consecutive_current_total_reports_observed_within_seconds'], 5)

    def test_hand_calculated_reassignment_and_day_boundary(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript('''CREATE TABLE sales(sale_id, customer_id, sale_day, revenue_cents);
CREATE TABLE customers(customer_id, territory_id, version);
INSERT INTO customers VALUES (1,1,1),(2,2,1),(3,1,1);
INSERT INTO sales VALUES (1,1,59,500),(2,1,60,200),(3,2,89,300),(4,3,89,200);''')
            total = {'family': 'territory_totals'}
            portfolio = {'family': 'portfolio', 'territory': 1}
            self.assertEqual(normalize(db.execute(query(total))), [[1,3,900],[2,1,300]])
            self.assertEqual(normalize(db.execute(query(portfolio))), [[1,1,200],[3,1,200]])
            db.execute('UPDATE customers SET territory_id=2 WHERE customer_id=1')
            self.assertEqual(normalize(db.execute(query(total))), [[1,1,200],[2,3,1000]])
            self.assertEqual(normalize(db.execute(query(portfolio))), [[3,1,200]])
            self.assertEqual(normalize(db.execute(query({'family':'customer','customer':1}))),
                             [[2,59,1,500],[2,60,1,200]])

    def test_generator_reproducibility_and_update_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a', Path(tmp)/'b'
            ma = generate(a, sales=5000, customers=1000, territories=10)
            mb = generate(b, sales=5000, customers=1000, territories=10)
            self.assertEqual(ma, mb)
            baseline = {c:t for c,t,v in rows(a/'customers.csv.gz')}
            small, large = list(rows(a/'changes_01.csv.gz')), list(rows(a/'changes_10.csv.gz'))
            self.assertEqual(len(small), 10)
            self.assertEqual(len(large), 100)
            self.assertEqual(small, large[:10])
            self.assertEqual(len({c for c,t in large}), len(large))
            self.assertTrue(all(baseline[c] != t for c,t in large))
            expected = oracle(a)
            facts = list(rows(a/'sales.csv.gz'))
            self.assertEqual(expected['fact_totals'], [[len(facts), sum(r[3] for r in facts)]])
            for pct in ('0','1','10'):
                self.assertEqual(sum(r[1] for r in expected[pct]['territory_totals_90d']), len(facts))
                self.assertEqual(sum(r[2] for r in expected[pct]['territory_totals_90d']), sum(r[3] for r in facts))
            self.assertNotEqual(expected['0']['territory_totals_90d'], expected['10']['territory_totals_90d'])

    def test_checksum_and_overwrite_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'data'
            generate(path, sales=100, customers=100, territories=2)
            with self.assertRaises(FileExistsError):
                generate(path, sales=100, customers=100, territories=2)
            with (path/'sales.csv.gz').open('ab') as f:
                f.write(b'changed')
            with self.assertRaises(ValueError):
                verify_files(path)


if __name__ == '__main__':
    unittest.main()
