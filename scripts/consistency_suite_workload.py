"""Four matched business workflows, varying only publication coordination within a platform."""

from pathlib import Path
import time

from check_connection import DEFAULT_CREDENTIALS
from publication_workload import PublicationWorkload, sql_report
from probe_atomic_publication import quota
from run_correctness import safe_error
from territory_data import normalize, rows

MODES = {
    'sf_transaction': 'snowflake',
    'sf_independent': 'snowflake',
    'ch_direct': 'clickhouse',
    'ch_publication': 'clickhouse',
}


class ConsistencyWorkload(PublicationWorkload):
    def __init__(self, mode, prefix, run_id, reader=False, credentials=DEFAULT_CREDENTIALS):
        self.mode = mode
        self.coordinated = mode in ('sf_transaction', 'ch_publication')
        super().__init__(MODES[mode], prefix, run_id, reader=reader, credentials=credentials)
        if self.sf:
            # Explicit in both SF arms; BEGIN overrides it for the transaction arm.
            self.db.execute('ALTER SESSION SET AUTOCOMMIT = TRUE')

    def setup(self, directory):
        if self.sf or self.coordinated:
            return super().setup(directory)
        self.db.execute(f'''CREATE TABLE {self.customers}
(customer_id UInt64,territory_id UInt16,version UInt64) ENGINE=MergeTree ORDER BY(customer_id,version)''')
        self.db.execute(f'''CREATE TABLE {self.quotas}
(territory_id UInt16,quota_cents Int64,version UInt64) ENGINE=MergeTree ORDER BY(territory_id,version)''')
        self.db.insert_rows(self.customers, list(rows(Path(directory)/'customers.csv.gz')),
                            ['customer_id','territory_id','version'])
        self.db.insert_rows(self.quotas, [(t,quota(t,0),1) for t in range(1,101)],
                            ['territory_id','quota_cents','version'])

    def report(self, territory=None):
        if self.sf or self.coordinated:
            return super().report(territory)
        # Latest-value resolution stays identical to the coordinated CH arm, except
        # that there is no manifest request or committed-version WHERE filter.
        c = f'(SELECT customer_id,argMax(territory_id,version) AS territory_id FROM {self.customers} GROUP BY customer_id)'
        q = f'(SELECT territory_id,argMax(quota_cents,version) AS quota_cents,max(version) AS publication_version FROM {self.quotas} GROUP BY territory_id)'
        return normalize(self.db.execute(sql_report(self.sales,c,q,territory,'publication_version'))), None

    def update(self, change, changes, sentinel):
        version, state = change['version'], change['state']
        values = changes if state else [(c,(c-1)%100+1) for c,_ in changes]
        # The failed attempt and its retry have identical business payloads. The
        # older capability probe separately covers failed-only sentinel leakage.
        result = {'customer_rows_submitted':len(values), 'quota_rows_submitted':0, 'steps':[]}
        base = time.monotonic()

        def step(name, operation):
            item = {'name':name, 'start_seconds':time.monotonic()-base}
            try:
                value = operation()
                item['status'] = 'completed'
                return value
            except Exception:
                item['status'] = 'raised'
                raise
            finally:
                item['end_seconds'] = time.monotonic()-base
                result['steps'].append(item)

        try:
            if self.sf:
                if self.coordinated:
                    step('begin', lambda:self.db.execute('BEGIN TRANSACTION'))
                    self.open_transaction = True
                literal = ','.join(f'({c},{t})' for c,t in values)
                step('customer_write', lambda:self.db.execute(f'''MERGE INTO {self.customers} t
USING(SELECT column1 AS customer_id,column2 AS territory_id FROM VALUES {literal}) s
ON t.customer_id=s.customer_id WHEN MATCHED THEN UPDATE SET t.territory_id=s.territory_id,t.version={version}'''))
            else:
                step('customer_write', lambda:self.db.insert_rows(self.customers,
                     [(c,t,version) for c,t in values], ['customer_id','territory_id','version']))
            if change['fail']:
                sql = f'INSERT INTO {self.quotas}(nonexistent_column_for_failure_probe) VALUES(1)'
                try:
                    step('injected_failure', lambda:self.db.execute(sql))
                except Exception as exc:
                    code = getattr(exc,'errno',getattr(exc,'code',None))
                    result['injected_error'] = {'code':code,'message':safe_error(exc, getattr(self, 'credentials', DEFAULT_CREDENTIALS)),
                                                'query_id':getattr(exc,'sfqid',None),'sql':sql}
                    self.db.operations.append({'expected_failure':result['injected_error']})
                    if code != (904 if self.sf else 16):
                        raise
                else:
                    raise AssertionError('Injected invalid-column statement unexpectedly succeeded')
                if self.sf and self.coordinated:
                    step('rollback', lambda:self.db.execute('ROLLBACK'))
                    self.open_transaction = False
                result.update(status='aborted_expected' if self.coordinated else 'failed_expected_partial_retained',
                              failure_handling=('native_rollback' if self.sf and self.coordinated else
                                                'withhold_publication_marker' if self.coordinated else
                                                'no_cross_table_rollback_or_publication_filter'))
            else:
                if self.sf:
                    step('quota_write', lambda:self.db.execute(f'''UPDATE {self.quotas} SET quota_cents=500000000+territory_id*1000000
+(MOD(territory_id,5)-2)*25000000*{state},version={version}'''))
                    if self.coordinated:
                        step('commit', lambda:self.db.execute('COMMIT'))
                        self.open_transaction = False
                else:
                    step('quota_write', lambda:self.db.insert_rows(self.quotas,
                         [(t,quota(t,state),version) for t in range(1,101)], ['territory_id','quota_cents','version']))
                    if self.coordinated:
                        step('publish_marker', lambda:self.db.insert_rows(self.published, [(version,)], ['version']))
                result.update(status='published' if self.coordinated else 'writes_completed_independently',
                              quota_rows_submitted=100)
            return result
        except Exception:
            if self.open_transaction:
                step('rollback_unexpected_error', lambda:self.db.execute('ROLLBACK'))
                self.open_transaction = False
            raise

    def snapshot(self):
        if self.sf or self.coordinated:
            result = super().snapshot()
        else:
            result = {'ddl': {name:self.db.execute(f'SHOW CREATE TABLE {table}')
                              for name,table in [('customers',self.customers),('quotas',self.quotas)]},
                      'version':self.db.execute('SELECT version()'),
                      'settings':self.db.execute("SELECT name,value FROM system.settings WHERE name IN ('max_threads','max_memory_usage','use_query_cache','select_sequential_consistency','async_insert','max_execution_time') ORDER BY name")}
        if self.sf:
            result['autocommit'] = self.db.execute("SHOW PARAMETERS LIKE 'AUTOCOMMIT' IN SESSION")
        result.update(mode=self.mode, coordinated=self.coordinated)
        return result
