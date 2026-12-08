"""Native transaction and coherent version-publication implementations for timed runs."""

import json
from pathlib import Path

from check_connection import DEFAULT_CREDENTIALS
from probe_atomic_publication import quota
from run_correctness import safe_error
from territory_data import normalize, rows, verify_files
from territory_platforms import ClickHouse, Snowflake

CHANGES = [
    {'scheduled_seconds': 60, 'version': 2, 'state': 1, 'fail': False},
    {'scheduled_seconds': 120, 'version': 3, 'state': 0, 'fail': False},
    {'scheduled_seconds': 180, 'version': 4, 'state': 1, 'fail': True},
    {'scheduled_seconds': 190, 'version': 5, 'state': 1, 'fail': False},
    {'scheduled_seconds': 240, 'version': 6, 'state': 0, 'fail': False},
]


def references(directory):
    directory = Path(directory)
    manifest = verify_files(directory)
    if (manifest['sales'], manifest['customers'], manifest['territories']) != (1_000_000, 100_000, 100):
        raise ValueError('This protocol requires the original 1M/100k/100 dataset')
    previous = json.loads((directory / 'expected.json').read_text())
    expected = {}
    for version, state in [(1, 0)] + [(c['version'], c['state']) for c in CHANGES if not c['fail']]:
        expected[version] = [r + [quota(r[0], state), version]
                             for r in previous[str(state * 10)]['territory_totals_90d']]
    return manifest, expected, previous['fact_totals']


def sql_report(sales, customers, quotas, territory=None, quota_version='version'):
    condition = '' if territory is None else f' AND c.territory_id={int(territory)}'
    return f'''SELECT c.territory_id, COUNT(*), SUM(s.revenue_cents), q.quota_cents, q.{quota_version}
FROM {sales} s INNER JOIN {customers} c ON s.customer_id=c.customer_id
INNER JOIN {quotas} q ON c.territory_id=q.territory_id
WHERE s.sale_day>=0 AND s.sale_day<90{condition}
GROUP BY c.territory_id,q.quota_cents,q.{quota_version} ORDER BY c.territory_id'''


class PublicationWorkload:
    def __init__(self, platform, prefix, run_id, reader=False, credentials=DEFAULT_CREDENTIALS):
        self.sf = platform == 'snowflake'
        self.reader = reader
        self.credentials = credentials
        self.db = (Snowflake(prefix, suspend_on_close=not reader, query_tag=run_id, credentials=credentials)
                   if self.sf else ClickHouse(prefix, credentials=credentials))
        if not self.sf:
            self.db.client.set_client_setting('select_sequential_consistency', 1)
            self.db.client.set_client_setting('log_comment', run_id)
        self.customers = self.db.base + '_customers'
        self.quotas = self.db.base + '_quotas'
        self.published = self.db.base + '_published'
        self.sales = ('BENCHMARK_DB.WORKLOAD.' if self.sf else 'benchmark_territory.') + 'territory_1m_v1_sales'
        self.open_transaction = False

    def setup(self, directory):
        directory = Path(directory)
        if self.sf:
            self.db.execute(f'''CREATE TRANSIENT TABLE {self.customers} DATA_RETENTION_TIME_IN_DAYS=0 AS
SELECT ROW_NUMBER() OVER(ORDER BY SEQ4()) AS customer_id,
MOD(customer_id-1,100)+1 AS territory_id,1::NUMBER(18,0) AS version
FROM TABLE(GENERATOR(ROWCOUNT=>100000))''')
            self.db.execute(f'''CREATE TRANSIENT TABLE {self.quotas}
(territory_id NUMBER(6,0),quota_cents NUMBER(18,0),version NUMBER(18,0)) DATA_RETENTION_TIME_IN_DAYS=0''')
            values = ','.join(f'({t},{quota(t,0)},1)' for t in range(1,101))
            self.db.execute(f'INSERT INTO {self.quotas} VALUES {values}')
        else:
            self.db.execute(f'''CREATE TABLE {self.customers}
(customer_id UInt64,territory_id UInt16,version UInt64) ENGINE=MergeTree ORDER BY(customer_id,version)''')
            self.db.execute(f'''CREATE TABLE {self.quotas}
(territory_id UInt16,quota_cents Int64,version UInt64) ENGINE=MergeTree ORDER BY(territory_id,version)''')
            self.db.execute(f'CREATE TABLE {self.published}(version UInt64) ENGINE=MergeTree ORDER BY version')
            self.db.insert_rows(self.customers, list(rows(directory/'customers.csv.gz')), ['customer_id','territory_id','version'])
            self.db.insert_rows(self.quotas, [(t,quota(t,0),1) for t in range(1,101)], ['territory_id','quota_cents','version'])
            self.db.insert_rows(self.published, [(1,)], ['version'])

    def report(self, territory=None):
        pinned = None
        c, q = self.customers, self.quotas
        if not self.sf:
            pinned = [int(r[0]) for r in self.db.execute(f'SELECT DISTINCT version FROM {self.published} ORDER BY version')]
            if not pinned:
                raise AssertionError('Missing published baseline')
            where = ' WHERE version IN (' + ','.join(map(str,pinned)) + ')'
            c = f'(SELECT customer_id,argMax(territory_id,version) AS territory_id FROM {self.customers}{where} GROUP BY customer_id)'
            q = f'(SELECT territory_id,argMax(quota_cents,version) AS quota_cents,max(version) AS publication_version FROM {self.quotas}{where} GROUP BY territory_id)'
        return normalize(self.db.execute(sql_report(self.sales,c,q,territory,'version' if self.sf else 'publication_version'))), pinned

    def update(self, change, changes, sentinel):
        version, state = change['version'], change['state']
        values = changes if state else [(c,(c-1)%100+1) for c,_ in changes]
        if change['fail']:
            values = values[:-1] + [(sentinel,sentinel%100+1)]
        result = {'customer_rows_submitted':len(values), 'quota_rows_submitted':0}
        try:
            if self.sf:
                self.db.execute('BEGIN TRANSACTION')
                self.open_transaction = True
                literal = ','.join(f'({c},{t})' for c,t in values)
                self.db.execute(f'''MERGE INTO {self.customers} t
USING(SELECT column1 AS customer_id,column2 AS territory_id FROM VALUES {literal}) s
ON t.customer_id=s.customer_id WHEN MATCHED THEN UPDATE SET t.territory_id=s.territory_id,t.version={version}''')
            else:
                self.db.insert_rows(self.customers, [(c,t,version) for c,t in values], ['customer_id','territory_id','version'])
            if change['fail']:
                sql = f'INSERT INTO {self.quotas}(nonexistent_column_for_failure_probe) VALUES(1)'
                try:
                    self.db.execute(sql)
                except Exception as exc:
                    code = getattr(exc,'errno',getattr(exc,'code',None))
                    result['injected_error'] = {'code':code,'message':safe_error(exc, getattr(self, 'credentials', DEFAULT_CREDENTIALS)),'query_id':getattr(exc,'sfqid',None),'sql':sql}
                    self.db.operations.append({'expected_failure':result['injected_error']})
                    if code != (904 if self.sf else 16):
                        raise
                else:
                    raise AssertionError('Injected invalid-column statement unexpectedly succeeded')
                if self.sf:
                    self.db.execute('ROLLBACK')
                    self.open_transaction = False
                result['status'] = 'aborted_expected'
            else:
                if self.sf:
                    self.db.execute(f'''UPDATE {self.quotas} SET quota_cents=500000000+territory_id*1000000
+(MOD(territory_id,5)-2)*25000000*{state},version={version}''')
                    self.db.execute('COMMIT')
                    self.open_transaction = False
                else:
                    self.db.insert_rows(self.quotas, [(t,quota(t,state),version) for t in range(1,101)], ['territory_id','quota_cents','version'])
                    self.db.insert_rows(self.published, [(version,)], ['version'])
                result.update(status='published',quota_rows_submitted=100)
            return result
        except Exception:
            if self.open_transaction:
                self.db.execute('ROLLBACK')
                self.open_transaction = False
            raise

    def snapshot(self):
        tables = [('customers',self.customers),('quotas',self.quotas)]
        if not self.sf:
            tables.append(('published',self.published))
        result = {'ddl':{name:self.db.execute(f"SELECT GET_DDL('TABLE','{table}')" if self.sf else f'SHOW CREATE TABLE {table}') for name,table in tables}}
        if self.sf:
            result.update(version=self.db.execute('SELECT CURRENT_VERSION(),CURRENT_REGION()'),
                          warehouses=self.db.execute("SHOW WAREHOUSES LIKE 'BENCHMARK_%'"))
        else:
            result.update(version=self.db.execute('SELECT version()'),
                          settings=self.db.execute("SELECT name,value FROM system.settings WHERE name IN ('max_threads','max_memory_usage','use_query_cache','select_sequential_consistency','async_insert','max_execution_time') ORDER BY name"))
        return result

    def storage_snapshot(self):
        if self.sf:
            # INFORMATION_SCHEMA shows active table bytes; this is not complete storage billing.
            return self.db.execute(f"SELECT TABLE_NAME,ROW_COUNT,BYTES FROM BENCHMARK_DB.INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='WORKLOAD' AND TABLE_NAME LIKE '{self.db.base.split('.')[-1].upper()}_%' ORDER BY TABLE_NAME")
        return self.db.execute(f"SELECT name,total_rows,total_bytes FROM system.tables WHERE database='benchmark_territory' AND startsWith(name,'{self.db.base.split('.')[-1]}_') ORDER BY name")

    def close(self):
        if self.open_transaction:
            self.db.execute('ROLLBACK')
            self.open_transaction = False
        self.db.close()
