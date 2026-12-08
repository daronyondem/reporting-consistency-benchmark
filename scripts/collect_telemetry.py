"""Collect bounded server evidence after timing; compute requires an explicit CLI flag."""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path

from check_connection import read_credentials, DEFAULT_CREDENTIALS
from run_correctness import safe_error

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=['snowflake', 'clickhouse'], required=True)
    parser.add_argument('--allow-compute', action='store_true', help='Allow standard Snowflake compute for metadata SELECTs, then suspend it')
    parser.add_argument('--credentials', type=Path, default=DEFAULT_CREDENTIALS)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    record = {'kind': 'post_pilot_telemetry', 'platform': args.platform,
              'started_at_utc': datetime.now(timezone.utc).isoformat(), 'queries': [],
              'allow_compute': args.allow_compute}
    c = read_credentials(args.credentials)[args.platform]
    if args.platform == 'snowflake':
        import snowflake.connector
        connection = snowflake.connector.connect(
            account=c['account'], user=c['user'], role=c['role'], authenticator='SNOWFLAKE_JWT',
            private_key_file=str(Path(c['private_key_file']).expanduser()),
            **({'warehouse':'BENCHMARK_STANDARD_WH'} if args.allow_compute else {}),
            login_timeout=20, network_timeout=30, socket_timeout=30,
            session_parameters={'QUERY_TAG': 'territory_post_pilot_telemetry', 'STATEMENT_TIMEOUT_IN_SECONDS':20})
        sqls = [
            "SHOW WAREHOUSES LIKE 'BENCHMARK_%'",
            "SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'",
            '''SELECT QUERY_ID, QUERY_TYPE, EXECUTION_STATUS, START_TIME, END_TIME,
TOTAL_ELAPSED_TIME, COMPILATION_TIME, EXECUTION_TIME, QUEUED_PROVISIONING_TIME,
QUEUED_OVERLOAD_TIME, BYTES_SCANNED, ROWS_PRODUCED, QUERY_TAG
FROM TABLE(BENCHMARK_DB.INFORMATION_SCHEMA.QUERY_HISTORY(RESULT_LIMIT=>1000))
WHERE QUERY_TAG LIKE 'territory_feasibility_%' ORDER BY START_TIME''',
            '''SELECT START_TIME, END_TIME, WAREHOUSE_NAME, CREDITS_USED_COMPUTE, CREDITS_USED_CLOUD_SERVICES
FROM TABLE(BENCHMARK_DB.INFORMATION_SCHEMA.WAREHOUSE_METERING_HISTORY(
DATE_RANGE_START=>DATEADD('hour',-2,CURRENT_TIMESTAMP()),WAREHOUSE_NAME=>'BENCHMARK_STANDARD_WH'))
ORDER BY START_TIME''',
        ]
        try:
            for sql in sqls:
                item = {'sql': sql}
                try:
                    if args.allow_compute and sql.startswith('SELECT'):
                        monitor = next(q['rows'] for q in record['queries'] if q['sql'].startswith('SHOW RESOURCE'))
                        if not monitor or float(monitor[0][2]) >= 2:
                            raise RuntimeError('Pilot credit guard reached')
                    with connection.cursor() as cur:
                        cur.execute(sql)
                        item.update(status='passed', query_id=cur.sfqid,
                                    columns=[col[0] for col in cur.description], rows=cur.fetchall())
                except Exception as exc:
                    item.update(status='failed', message=safe_error(exc, args.credentials), error_code=getattr(exc,'errno',None))
                record['queries'].append(item)
        finally:
            try:
                if args.allow_compute:
                    with connection.cursor() as cur:
                        cur.execute("SHOW WAREHOUSES LIKE 'BENCHMARK_STANDARD_WH'")
                        state = cur.fetchall()
                        if state and state[0][1] != 'SUSPENDED':
                            cur.execute('ALTER WAREHOUSE BENCHMARK_STANDARD_WH SUSPEND')
                        cur.execute("SHOW WAREHOUSES LIKE 'BENCHMARK_%'")
                        record['cleanup_warehouses'] = cur.fetchall()
            finally:
                connection.close()
    else:
        import clickhouse_connect
        connection = clickhouse_connect.get_client(host=c['host'], port=int(c.get('port',8443)),
            username=c['username'],password=c['password'],secure=True,verify=True,
            connect_timeout=15,send_receive_timeout=30,query_retries=0,
            settings={'max_execution_time':20,'max_threads':2,'use_query_cache':0})
        try:
            sql = 'SELECT DISTINCT cluster FROM system.clusters ORDER BY cluster'
            result = connection.query(sql)
            record['queries'].append({'sql':sql, 'query_id':result.query_id, 'columns':result.column_names,
                                      'rows':result.result_set, 'status':'passed'})
            if ('default',) not in result.result_set:
                raise RuntimeError('Expected default cluster not observed; refusing partial-node telemetry')
            sql = '''SELECT query_id, type, query_start_time_microseconds, query_duration_ms,
read_rows, read_bytes, written_rows, written_bytes, result_rows, memory_usage,
ProfileEvents['UserTimeMicroseconds'] AS user_cpu_us,
ProfileEvents['SystemTimeMicroseconds'] AS system_cpu_us, query
FROM clusterAllReplicas('default', system.query_log)
WHERE event_time >= now() - INTERVAL 2 HOUR AND type = 'QueryFinish'
AND positionCaseInsensitive(query, 'benchmark_territory.territory_1m_v1') > 0
ORDER BY query_start_time_microseconds LIMIT 2000'''
            result = connection.query(sql)
            record['queries'].append({'sql':sql, 'query_id':result.query_id, 'columns':result.column_names,
                                      'rows':result.result_set, 'status':'passed'})
        except Exception as exc:
            record['error'] = safe_error(exc, args.credentials)
        finally:
            connection.close()
    record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
    output = ROOT/'results/setup'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+args.platform+'_telemetry.json')
    output.write_text(json.dumps(record,indent=2,default=str)+'\n')
    print(json.dumps({'evidence':str(output.relative_to(ROOT)),
                      'queries':[{'status':q['status'],'rows':len(q.get('rows',[])), 'error':q.get('message')} for q in record['queries']],
                      'error':record.get('error')},indent=2))


if __name__ == '__main__':
    main()
