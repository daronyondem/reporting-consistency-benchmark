"""Read server history and cost evidence only after the timed matrix has completed."""

import argparse
from datetime import datetime,timezone
import json
import logging
from pathlib import Path

from check_connection import DEFAULT_CREDENTIALS
from publication_workload import PublicationWorkload
from run_correctness import safe_error
from territory_data import digest

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform',choices=['snowflake','clickhouse'],required=True)
    parser.add_argument('--matrix',type=Path,required=True)
    parser.add_argument('--credentials',type=Path,default=DEFAULT_CREDENTIALS)
    args=parser.parse_args()
    matrix=json.loads(args.matrix.read_text())
    if matrix['status'] not in ('completed','stopped_after_failure'):
        raise RuntimeError('Refusing diagnostic queries while matrix is running')
    logging.disable(logging.CRITICAL)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    record={'kind':'consistency_post_matrix_telemetry','platform':args.platform,
            'started_at_utc':datetime.now(timezone.utc).isoformat(),
            'matrix':str(args.matrix),'matrix_sha256':digest(args.matrix),'queries':[]}
    client=None
    try:
        client=PublicationWorkload(args.platform,'csuite_telemetry','consistency_post_matrix_telemetry',credentials=args.credentials)
        if args.platform=='snowflake':
            monitors=client.db.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")
            record['monitor_before']=monitors
            if not monitors or float(monitors[0][2])>=2:raise RuntimeError('Two-credit guard reached')
            sqls=[
                ('query_history', '''SELECT QUERY_ID,QUERY_TYPE,EXECUTION_STATUS,START_TIME,END_TIME,
TOTAL_ELAPSED_TIME,COMPILATION_TIME,EXECUTION_TIME,QUEUED_PROVISIONING_TIME,
QUEUED_OVERLOAD_TIME,BYTES_SCANNED,ROWS_PRODUCED,QUERY_TAG,ERROR_CODE
FROM TABLE(BENCHMARK_DB.INFORMATION_SCHEMA.QUERY_HISTORY(RESULT_LIMIT=>10000))
WHERE QUERY_TAG LIKE 'consistency_suite_%' ORDER BY START_TIME'''),
                ('warehouse_metering_information_schema', '''SELECT START_TIME,END_TIME,WAREHOUSE_NAME,CREDITS_USED_COMPUTE,CREDITS_USED_CLOUD_SERVICES
FROM TABLE(BENCHMARK_DB.INFORMATION_SCHEMA.WAREHOUSE_METERING_HISTORY(
DATE_RANGE_START=>DATEADD('hour',-6,CURRENT_TIMESTAMP()),WAREHOUSE_NAME=>'BENCHMARK_STANDARD_WH'))
ORDER BY START_TIME'''),
                ('warehouse_metering_account_usage', '''SELECT START_TIME,END_TIME,WAREHOUSE_NAME,CREDITS_USED_COMPUTE,CREDITS_USED_CLOUD_SERVICES
FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY WHERE WAREHOUSE_NAME='BENCHMARK_STANDARD_WH'
AND START_TIME>=DATEADD('hour',-6,CURRENT_TIMESTAMP()) ORDER BY START_TIME'''),
                ('daily_billed_usage', '''SELECT USAGE_DATE,SERVICE_TYPE,CREDITS_USED_COMPUTE,CREDITS_USED_CLOUD_SERVICES,
CREDITS_ADJUSTMENT_CLOUD_SERVICES,CREDITS_BILLED FROM SNOWFLAKE.ACCOUNT_USAGE.METERING_DAILY_HISTORY
WHERE USAGE_DATE>=DATEADD('day',-1,CURRENT_DATE()) ORDER BY USAGE_DATE,SERVICE_TYPE'''),
                ('organization_currency_usage', '''SELECT USAGE_DATE,SERVICE_TYPE,USAGE,USAGE_IN_CURRENCY,CURRENCY
FROM SNOWFLAKE.ORGANIZATION_USAGE.USAGE_IN_CURRENCY_DAILY
WHERE USAGE_DATE>=DATEADD('day',-1,CURRENT_DATE()) ORDER BY USAGE_DATE,SERVICE_TYPE'''),
                ('active_table_bytes', '''SELECT TABLE_NAME,ROW_COUNT,BYTES
FROM BENCHMARK_DB.INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='WORKLOAD'
AND (TABLE_NAME LIKE 'CSUITE_%' OR TABLE_NAME='TERRITORY_1M_V1_SALES') ORDER BY TABLE_NAME'''),
            ]
        else:
            sqls=[
                ('query_history', '''SELECT query_id,type,exception_code,query_start_time_microseconds,query_duration_ms,
read_rows,read_bytes,written_rows,written_bytes,result_rows,result_bytes,memory_usage,
ProfileEvents['UserTimeMicroseconds'] AS user_cpu_us,ProfileEvents['SystemTimeMicroseconds'] AS system_cpu_us,
log_comment,query,hostName() AS host,is_initial_query
FROM clusterAllReplicas('default',system.query_log)
WHERE event_time>=now()-INTERVAL 6 HOUR AND log_comment LIKE 'consistency_suite_%' AND is_initial_query=1
AND type IN ('QueryFinish','ExceptionBeforeStart','ExceptionWhileProcessing')
ORDER BY query_start_time_microseconds LIMIT 20000'''),
                ('active_table_bytes', '''SELECT name,total_rows,total_bytes FROM system.tables
WHERE database='benchmark_territory' AND (startsWith(name,'csuite_') OR name='territory_1m_v1_sales')
ORDER BY name'''),
                ('replica_resource_metrics', '''SELECT hostName() AS host,metric,value
FROM clusterAllReplicas('default',system.asynchronous_metrics)
WHERE positionCaseInsensitive(metric,'cgroup')>0 OR metric IN ('OSMemoryTotal','NumberOfPhysicalCPUCores')
ORDER BY host,metric'''),
            ]
        for name,sql in sqls:
            item={'name':name,'sql':sql}
            try:
                if args.platform=='snowflake':
                    with client.db.client.cursor() as cur:
                        cur.execute(sql)
                        item.update(status='passed',query_id=cur.sfqid,columns=[c[0] for c in cur.description],rows=cur.fetchall())
                else:
                    result=client.db.client.query(sql)
                    item.update(status='passed',query_id=result.query_id,columns=result.column_names,rows=result.result_set)
            except Exception as exc:
                item.update(status='failed',error_code=getattr(exc,'errno',getattr(exc,'code',None)),error_message=safe_error(exc,args.credentials))
            record['queries'].append(item)
    except Exception as exc:record['error_message']=safe_error(exc,args.credentials)
    finally:
        if client:
            try:
                client.close()
                record['cleanup_snapshot']=getattr(client.db,'cleanup_snapshot',None)
            except Exception as exc:record['cleanup_error']=safe_error(exc,args.credentials)
        record['completed_at_utc']=datetime.now(timezone.utc).isoformat()
        path=ROOT/'results/consistency-suite'/f'{stamp}_{args.platform}_telemetry.json'
        path.write_text(json.dumps(record,indent=2,default=str)+'\n')
    print(json.dumps({'evidence':str(path.relative_to(ROOT)),
                      'queries':[{'name':q['name'],'status':q['status'],'rows':len(q.get('rows',[])),
                                  'error_code':q.get('error_code')} for q in record['queries']],
                      'error':record.get('error_message'),'cleanup_error':record.get('cleanup_error')},indent=2))


if __name__=='__main__':main()
