"""Meaningful contract tests: mixed states, freshness deadlines and out-of-order replies."""

from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from publication_workload import sql_report
from run_publication_performance import assess_request,classify_result,publication_bounds
from territory_data import normalize


class PublicationTest(unittest.TestCase):
    def test_report_has_hand_calculated_ownership_quota_and_version(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript('''CREATE TABLE sales(customer_id,sale_day,revenue_cents);
CREATE TABLE customers(customer_id,territory_id);
CREATE TABLE quotas(territory_id,quota_cents,version);
INSERT INTO sales VALUES(1,0,100),(2,89,200),(1,90,999);
INSERT INTO customers VALUES(1,1),(2,2);
INSERT INTO quotas VALUES(1,1000,1),(2,2000,1);''')
            before=normalize(db.execute(sql_report('sales','customers','quotas')))
            self.assertEqual(before,[[1,1,100,1000,1],[2,1,200,2000,1]])
            db.execute('UPDATE customers SET territory_id=1 WHERE customer_id=2')
            mixed=normalize(db.execute(sql_report('sales','customers','quotas')))
            db.execute('UPDATE quotas SET quota_cents=3000,version=2 WHERE territory_id=1')
            after=normalize(db.execute(sql_report('sales','customers','quotas')))
            self.assertEqual(after,[[1,2,300,3000,2]])
            self.assertIsNone(classify_result(mixed,{1:before,2:after},None))
            self.assertEqual(classify_result(after,{1:before,2:after},1),2)

    def test_fast_old_reports_fail_after_freshness_deadline(self):
        updates=[{'version':2,'fail':False,'submitted_seconds':60},
                 {'version':4,'fail':True,'submitted_seconds':180}]
        request={'status':'ok','observed_version':1,'actual_start_seconds':89.9,
                 'completed_seconds':90.0,'response_from_schedule_seconds':.1}
        self.assertTrue(assess_request(request,updates)['qualifying'])
        request.update(actual_start_seconds=90,completed_seconds=90.1)
        self.assertFalse(assess_request(request,updates)['fresh_enough'])
        request.update(actual_start_seconds=215,completed_seconds=215.1,observed_version=2)
        self.assertTrue(assess_request(request,updates)['qualifying'])
        request['observed_version']=4
        self.assertFalse(assess_request(request,updates)['correct'])

    def test_future_versions_and_dropped_requests_never_qualify(self):
        update={'version':2,'fail':False,'submitted_seconds':60}
        request={'status':'ok','observed_version':2,'actual_start_seconds':59,
                 'completed_seconds':59.9,'response_from_schedule_seconds':.9}
        self.assertFalse(assess_request(request,[update])['correct'])
        self.assertFalse(assess_request({'status':'dropped'},[update])['qualifying'])

    def test_out_of_order_confirmation_and_drops(self):
        update={'version':2,'submitted_seconds':60}
        def r(seq,start,end,version=2,status='ok'):
            return {'sequence':seq,'family':'all_territories','scheduled_seconds':start,
                    'actual_start_seconds':start,'completed_seconds':end,
                    'status':status,'observed_version':version}
        observations=[r(0,61,65),r(1,62,63)]
        bound=publication_bounds(observations,update)
        self.assertEqual(bound['first_current_observed_within_seconds'],3)
        self.assertEqual(bound['two_consecutive_current_observed_within_seconds'],5)
        interrupted=[r(0,61,61.1),r(1,62,62,status='dropped'),r(2,63,63.1)]
        self.assertIsNone(publication_bounds(interrupted,update)['two_consecutive_current_observed_within_seconds'])


if __name__=='__main__':unittest.main()
