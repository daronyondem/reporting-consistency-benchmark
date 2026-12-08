"""Bounded cloud adapters for the joined-table correctness baseline."""

from pathlib import Path
import re
import time

from check_connection import read_credentials, DEFAULT_CREDENTIALS, ROOT
from territory_data import rows, query

WAREHOUSE = 'BENCHMARK_STANDARD_WH'


def identifier(value):
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,48}', value):
        raise ValueError('Invalid experiment identifier')
    return value


class ClickHouse:
    def __init__(self, prefix, credentials=DEFAULT_CREDENTIALS):
        import clickhouse_connect
        c = read_credentials(credentials)['clickhouse']
        self.client = clickhouse_connect.get_client(
            host=c['host'], port=int(c.get('port', 8443)), username=c['username'], password=c['password'],
            secure=True, verify=True, connect_timeout=15, send_receive_timeout=40,
            query_retries=0, settings={'max_execution_time': 30, 'use_query_cache': 0,
                                       'async_insert': 0, 'log_queries': 1})
        self.base = 'benchmark_territory.' + identifier(prefix)
        self.operations = []

    def execute(self, sql):
        start = time.monotonic()
        result = self.client.query(sql)
        self.operations.append({'sql': sql, 'query_id': result.query_id,
                                'elapsed_seconds': time.monotonic() - start})
        return result.result_set

    def setup(self):
        self.execute('CREATE DATABASE IF NOT EXISTS benchmark_territory')
        self.execute(f'''CREATE TABLE {self.base}_sales (sale_id UInt64, customer_id UInt64,
sale_day UInt16, revenue_cents Int64) ENGINE=MergeTree ORDER BY (customer_id, sale_day, sale_id)''')
        self.execute(f'''CREATE TABLE {self.base}_customers (customer_id UInt64,
territory_id UInt16, version UInt64) ENGINE=ReplacingMergeTree(version) ORDER BY customer_id''')

    def insert_rows(self, table, values, columns):
        start = time.monotonic()
        summary = self.client.insert(table, values, column_names=columns)
        self.operations.append({'operation': 'native_insert', 'table': table, 'rows': len(values),
                                'query_id': summary.query_id(),
                                'elapsed_seconds': time.monotonic() - start})

    def load(self, directory):
        for name, columns in [('customers', ['customer_id', 'territory_id', 'version']),
                              ('sales', ['sale_id', 'customer_id', 'sale_day', 'revenue_cents'])]:
            batch = []
            for row in rows(Path(directory) / f'{name}.csv.gz'):
                batch.append(row)
                if len(batch) == 100_000:
                    self.insert_rows(self.base + '_' + name, batch, columns)
                    batch = []
            if batch:
                self.insert_rows(self.base + '_' + name, batch, columns)

    def report(self, case):
        dimension = f'(SELECT customer_id, territory_id FROM {self.base}_customers FINAL)'
        return self.execute(query(case, self.base + '_sales', dimension))

    def update(self, changes, version):
        self.insert_rows(self.base + '_customers', [(c, t, version) for c, t in changes],
                         ['customer_id', 'territory_id', 'version'])

    def fact_totals(self):
        return self.execute(f'SELECT COUNT(*), SUM(revenue_cents) FROM {self.base}_sales')

    def snapshot(self):
        return {'version': self.execute('SELECT version()'),
                'ddl': {name: self.execute(f'SHOW CREATE TABLE {self.base}_{name}') for name in ('sales', 'customers')},
                'settings': self.execute("SELECT name, value FROM system.settings WHERE name IN ('max_threads', 'max_memory_usage', 'max_execution_time', 'use_query_cache', 'join_algorithm', 'async_insert', 'select_sequential_consistency') ORDER BY name")}

    def close(self):
        self.client.close()


class Snowflake:
    def __init__(self, prefix, suspend_on_close=True, query_tag='territory_correctness_not_benchmark',
                 credentials=DEFAULT_CREDENTIALS):
        import snowflake.connector
        c = read_credentials(credentials)['snowflake']
        self.client = snowflake.connector.connect(
            account=c['account'], user=c['user'], role=c['role'], authenticator='SNOWFLAKE_JWT',
            private_key_file=str(Path(c['private_key_file']).expanduser()),
            database='BENCHMARK_DB', schema='WORKLOAD', warehouse=WAREHOUSE,
            login_timeout=20, network_timeout=40, socket_timeout=40,
            session_parameters={'QUERY_TAG': query_tag,
                                'STATEMENT_TIMEOUT_IN_SECONDS': 30, 'STATEMENT_QUEUED_TIMEOUT_IN_SECONDS': 10,
                                'USE_CACHED_RESULT': False, 'ABORT_DETACHED_QUERY': True})
        self.base = 'BENCHMARK_DB.WORKLOAD.' + identifier(prefix)
        self.operations = []
        self.suspend_on_close = suspend_on_close

    def execute(self, sql, logged_sql=None):
        start = time.monotonic()
        with self.client.cursor() as cur:
            cur.execute(sql)
            result = cur.fetchall()
            self.operations.append({'sql': logged_sql or sql, 'query_id': cur.sfqid,
                                    'elapsed_seconds': time.monotonic() - start})
        return result

    def setup(self):
        # Metadata checks happen before the first table load; never resume Interactive compute.
        monitors = self.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")
        if not monitors or float(monitors[0][2]) >= 2:
            raise RuntimeError('Pilot monitor missing or setup credit guard reached')
        self.execute(f'''CREATE TRANSIENT TABLE {self.base}_sales (sale_id NUMBER(18,0),
customer_id NUMBER(18,0), sale_day NUMBER(3,0), revenue_cents NUMBER(18,0)) DATA_RETENTION_TIME_IN_DAYS=0''')
        self.execute(f'''CREATE TRANSIENT TABLE {self.base}_customers (customer_id NUMBER(18,0),
territory_id NUMBER(6,0), version NUMBER(18,0)) DATA_RETENTION_TIME_IN_DAYS=0''')
        self.execute(f'CREATE STAGE {self.base}_stage')

    def load(self, directory):
        for name in ('customers', 'sales'):
            resolved = (Path(directory) / f'{name}.csv.gz').resolve()
            path = str(resolved).replace("'", "''")
            if resolved.is_relative_to(ROOT):
                display = '<BENCHMARK_ROOT>/' + resolved.relative_to(ROOT).as_posix()
            else:
                display = f'<LOCAL_DATA_DIR>/{name}.csv.gz'
            stage_target = f"@{self.base}_stage/{name}/ AUTO_COMPRESS=FALSE OVERWRITE=FALSE"
            self.execute(f"PUT 'file://{path}' {stage_target}",
                         logged_sql=f"PUT 'file://{display}' {stage_target}")
            self.execute(f'''COPY INTO {self.base}_{name} FROM @{self.base}_stage/{name}/
FILE_FORMAT=(TYPE=CSV COMPRESSION=GZIP FIELD_DELIMITER=',' SKIP_HEADER=0)
ON_ERROR=ABORT_STATEMENT PURGE=TRUE''')

    def report(self, case):
        return self.execute(query(case, self.base + '_sales', self.base + '_customers'))

    def update(self, changes, version):
        # One MERGE; integer-only generated payload. Includes statement construction in caller timing.
        if not changes or len(changes) > 10_000:
            raise ValueError('Pilot update must contain 1..10,000 unique customers')
        if len({c for c, _ in changes}) != len(changes):
            raise ValueError('Duplicate update keys')
        values = ','.join(f'({int(c)},{int(t)})' for c, t in changes)
        self.execute(f'''MERGE INTO {self.base}_customers t
USING (SELECT column1 AS customer_id, column2 AS territory_id FROM VALUES {values}) s
ON t.customer_id=s.customer_id
WHEN MATCHED THEN UPDATE SET t.territory_id=s.territory_id, t.version={int(version)}''')

    def fact_totals(self):
        return self.execute(f'SELECT COUNT(*), SUM(revenue_cents) FROM {self.base}_sales')

    def snapshot(self):
        return {'version_region': self.execute('SELECT CURRENT_VERSION(), CURRENT_REGION()'),
                'warehouses': self.execute("SHOW WAREHOUSES LIKE 'BENCHMARK_%'"),
                'monitor': self.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")}

    def close(self):
        try:
            if self.suspend_on_close:
                state = self.execute(f"SHOW WAREHOUSES LIKE '{WAREHOUSE}'")
                if state and state[0][1] != 'SUSPENDED':
                    self.execute(f'ALTER WAREHOUSE {WAREHOUSE} SUSPEND')
                self.cleanup_snapshot = {
                    'warehouses': self.execute("SHOW WAREHOUSES LIKE 'BENCHMARK_%'"),
                    'monitor': self.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")}
        finally:
            self.client.close()
