"""Verify error-rate denominators and that failure handling changes only the intended boundary."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from consistency_metrics import summarize_suite
from consistency_suite_workload import ConsistencyWorkload, MODES


class InjectedFailure(Exception):
    def __init__(self, code):
        self.errno = code
        super().__init__('intentional test error')


class RecordingDB:
    """Record driver interactions; this is not an emulator or claim about vendor semantics."""
    def __init__(self, sf):
        self.sf = sf
        self.operations = []
        self.statements = []
        self.inserts = []

    def execute(self, sql):
        self.statements.append(sql)
        if 'nonexistent_column_for_failure_probe' in sql:
            raise InjectedFailure(904 if self.sf else 16)
        return []

    def insert_rows(self, table, values, columns):
        self.inserts.append((table, list(values), columns))


class ConsistencySuiteTest(unittest.TestCase):
    def workload(self, mode):
        w = ConsistencyWorkload.__new__(ConsistencyWorkload)
        w.mode, w.sf = mode, MODES[mode]=='snowflake'
        w.coordinated = mode in ('sf_transaction','ch_publication')
        w.db = RecordingDB(w.sf)
        w.customers, w.quotas, w.published = 'customers','quotas','published'
        w.open_transaction = False
        return w

    def test_failed_customer_payload_matches_retry_and_no_failed_marker_is_published(self):
        for mode in ('ch_direct','ch_publication'):
            w = self.workload(mode)
            failed = w.update({'version':4,'state':1,'fail':True}, [(1,2),(2,1)], None)
            self.assertEqual([x[0] for x in w.db.inserts], ['customers'])
            first = w.db.inserts[0][1]
            w.update({'version':5,'state':1,'fail':False}, [(1,2),(2,1)], None)
            retried = w.db.inserts[1][1]
            self.assertEqual([r[:2] for r in first], [r[:2] for r in retried])
            markers = [r for table,values,_ in w.db.inserts if table=='published' for r in values]
            self.assertEqual(markers, [(5,)] if w.coordinated else [])
            self.assertEqual(failed['status'], 'aborted_expected' if w.coordinated else 'failed_expected_partial_retained')

    def test_snowflake_uses_explicit_rollback_only_in_transaction_arm(self):
        for mode in ('sf_transaction','sf_independent'):
            w = self.workload(mode)
            w.update({'version':4,'state':1,'fail':True}, [(1,2)], None)
            self.assertNotIn('COMMIT',w.db.statements)
            self.assertEqual('ROLLBACK' in w.db.statements,w.coordinated)
            self.assertEqual('BEGIN TRANSACTION' in w.db.statements,w.coordinated)
            self.assertFalse(w.open_transaction)

    def test_error_rates_do_not_hide_query_errors_drops_or_failed_phase(self):
        def good(t, version):
            return {'family':'all_territories','scheduled_seconds':t,'actual_start_seconds':t,
                    'completed_seconds':t+.1,'response_from_schedule_seconds':.1,
                    'scheduler_delay_seconds':0,'status':'ok','observed_version':version}
        requests = [good(1,1),good(181,None),
                    {'family':'one_territory','scheduled_seconds':182,'scheduler_delay_seconds':0,'status':'error'},
                    {'family':'one_territory','scheduled_seconds':183,'scheduler_delay_seconds':0,'status':'dropped'}]
        updates = [{'version':2,'fail':False,'submitted_seconds':60,'status':'writes_completed_independently'},
                   {'version':4,'fail':True,'submitted_seconds':180,'status':'failed_expected_partial_retained'}]
        result = summarize_suite(requests,updates)
        rates = result['overall_error_rates']
        self.assertEqual((rates['incorrect'],rates['returned'],rates['offered']), (1,2,4))
        self.assertEqual(rates['incorrect_fraction_of_returned'],.5)
        self.assertEqual(rates['incorrect_fraction_of_offered'],.25)
        self.assertEqual((rates['query_errors'],rates['dropped']), (1,1))
        self.assertEqual(result['phases']['baseline']['incorrect'],0)
        self.assertEqual(result['phases']['failed_attempt']['incorrect_fraction_of_returned'],1)
        self.assertFalse(result['contract_passed'])


if __name__=='__main__':
    unittest.main()
