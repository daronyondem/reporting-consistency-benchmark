# Security Policy

## Credential handling in this benchmark

- **Never store credentials inside the repository.** All cloud runners enforce that credential JSON files live outside the repository tree (default `~/.config/snowflake-clickhouse-benchmark/credentials.json`) with owner-only file permissions (`chmod 600`).
- **Private keys stay outside Git.** Keep Snowflake `.p8` / `.pem` keys in `~/.config/snowflake-clickhouse-benchmark/` with mode `600`.
- **Sanitized diagnostics.** Error loggers scrub configured credential values and replace local filesystem paths in `PUT` statements before writing JSON outputs. Always inspect newly generated `results/` files before sharing them publicly.

## Reporting a vulnerability or redaction issue

If you discover a credential-redaction gap in `scripts/` or any sensitive metadata in preserved artifacts, please report it privately via [GitHub Security Advisories](https://github.com/daronyondem/reporting-consistency-benchmark/security/advisories/new) rather than opening a public issue.
