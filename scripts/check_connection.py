"""Bounded connection checks. These observations are NOT benchmark measurements."""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import logging
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CREDENTIALS = Path.home() / ".config/snowflake-clickhouse-benchmark/credentials.json"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_credentials(path):
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Credentials must be stored outside this repository")
    if path.stat().st_mode & 0o077:
        raise PermissionError("Credential file must have owner-only permissions")
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def git_commit(root=ROOT):
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                                  capture_output=True, text=True)
    except OSError:
        return None
    return revision.stdout.strip() if revision.returncode == 0 else None


def check_clickhouse(config):
    import clickhouse_connect

    with clickhouse_connect.get_client(
        host=config["host"], port=int(config.get("port", 8443)),
        username=config["username"], password=config["password"],
        secure=True, verify=True,
        connect_timeout=10, send_receive_timeout=30, query_retries=0,
        client_name="interactive-benchmark-setup",
        settings={"max_execution_time": 10, "max_threads": 2,
                  "use_query_cache": 0, "log_comment": "benchmark_setup_not_measured"},
    ) as client:
        queries = []
        sql = "SELECT 1 AS connection_ok, version() AS server_version"
        result = client.query(sql)
        if result.result_set[0][0] != 1:
            raise RuntimeError("Unexpected connection-check result")
        queries.append({"sql": sql, "query_id": result.query_id,
                        "columns": result.column_names, "rows": result.result_set})
        sql = """SELECT name, value FROM system.settings
WHERE name IN ('max_threads', 'max_memory_usage', 'max_execution_time',
 'max_concurrent_queries_for_user', 'max_concurrent_queries_for_all_users',
 'use_query_cache', 'max_bytes_before_external_group_by',
 'max_bytes_before_external_sort') ORDER BY name"""
        result = client.query(sql)
        queries.append({"sql": sql, "query_id": result.query_id,
                        "columns": result.column_names, "rows": result.result_set})
        return {"queries": queries, "transport": "HTTPS", "port": 8443,
                "server_version": client.server_version,
                "note": "Settings include setup-only session overrides, not a frozen benchmark configuration."}


def check_snowflake(config):
    import snowflake.connector

    with snowflake.connector.connect(
        account=config["account"], user=config["user"], role=config["role"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=str(Path(config["private_key_file"]).expanduser()),
        login_timeout=20, network_timeout=30, socket_timeout=30,
        session_parameters={"QUERY_TAG": "benchmark_setup_not_measured",
                            "STATEMENT_TIMEOUT_IN_SECONDS": 20,
                            "USE_CACHED_RESULT": False},
    ) as connection:
        with connection.cursor() as cursor:
            sql = "SELECT 1 AS CONNECTION_OK, CURRENT_VERSION() AS SERVER_VERSION, CURRENT_REGION() AS REGION"
            cursor.execute(sql)
            rows = cursor.fetchall()
            if rows[0][0] != 1:
                raise RuntimeError("Unexpected connection-check result")
            return {"queries": [{"sql": sql, "query_id": cursor.sfqid,
                                  "columns": [column[0] for column in cursor.description],
                                  "rows": rows}],
                    "note": "No warehouse was explicitly selected or created by this check."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True, choices=["clickhouse", "snowflake"])
    parser.add_argument("--credentials", type=Path, default=DEFAULT_CREDENTIALS)
    args = parser.parse_args()
    # Avoid connection URLs or sensitive transport diagnostics in shareable output.
    logging.disable(logging.CRITICAL)
    started = time.monotonic()
    record = {
        "kind": "setup_connection_check", "is_benchmark_result": False,
        "started_at_utc": utc_now(), "platform": args.platform,
        "client_environment": {"python": platform.python_version(),
                               "os": platform.system(), "os_release": platform.release(),
                               "architecture": platform.machine()},
        "dependencies": {name: version(name) for name in
                         ["clickhouse-connect", "snowflake-connector-python"]},
        "script_sha256": digest(Path(__file__)), "lockfile_sha256": digest(ROOT / "uv.lock"),
    }
    record["git_commit"] = git_commit(ROOT)
    try:
        config = read_credentials(args.credentials)[args.platform]
        check = check_clickhouse if args.platform == "clickhouse" else check_snowflake
        record["observations"] = check(config)
        record["status"] = "passed"
    except Exception as exc:
        record["status"] = "failed"
        # Exception messages can contain credentials or account identifiers.
        # Keep only type and numeric error code in the shareable evidence.
        record["error_type"] = type(exc).__name__
        code = getattr(exc, "code", None) or getattr(exc, "errno", None)
        if isinstance(code, int):
            record["error_code"] = code
    record["completed_at_utc"] = utc_now()
    record["setup_wall_seconds_not_benchmark_latency"] = round(time.monotonic() - started, 3)
    output = ROOT / "results/setup" / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_" + args.platform + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2, default=str) + "\n")
    print(json.dumps({"platform": args.platform, "status": record["status"],
                      "evidence": str(output.relative_to(ROOT)),
                      "error_type": record.get("error_type")}, indent=2))
    return 0 if record["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
