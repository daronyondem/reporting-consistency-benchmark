# Sources consulted

Accessed September 28, 2026 during setup. Live pages can change; capture version/configuration
evidence for actual runs rather than treating a documentation page as proof of account state.

- [uv installation](https://docs.astral.sh/uv/getting-started/installation/): isolated Python package installation.
- [ClickHouse Connect API](https://clickhouse.com/docs/integrations/language-clients/python/driver-api): TLS connection, timeout and retry controls, client lifecycle.
- [ClickHouse scaling](https://clickhouse.com/docs/manage/scaling): configurable capacity boundaries; actual console settings require verification.
- [Snowflake key-pair authentication](https://docs.snowflake.com/en/user-guide/key-pair-auth): public-key registration and private-key client use.
- [Snowflake Interactive Warehouses](https://docs.snowflake.com/en/user-guide/interactive): candidate feature; account availability must be checked.
- [Snowflake trial accounts](https://docs.snowflake.com/en/user-guide/admin-trial-account): trial lifecycle; actual balance must be observed.
- [ClickHouse pricing](https://clickhouse.com/pricing): published trial and tier context; not a receipt or an account balance.

Background reading motivates the question; neither article is reproduced by the proposed study:

- [ClickHouse performance per dollar](https://clickhouse.com/blog/clickhouse-vs-snowflake-real-time-performance-per-dollar)
- [McKnight interactive analytics](https://mcknightcg.com/when-everyone-asks-at-once-designing-snowflake-for-interactive-analytics/)

- [Snowflake CREATE USER](https://docs.snowflake.com/en/sql-reference/sql/create-user): service identity template.
- [Snowflake Workspaces](https://docs.snowflake.com/en/user-guide/ui-snowsight/workspaces-working): create and run the registration SQL file.

- [Snowflake multi-statement requests](https://docs.snowflake.com/en/developer-guide/sql-api/submitting-multiple-statements): statement-count mismatch semantics.
- [Snowflake EXECUTE IMMEDIATE](https://docs.snowflake.com/en/sql-reference/sql/execute-immediate): an anonymous block counts as one statement even with multiple internal statements.

Rechecked September 29, 2026 for the matched correctness suite:

- [Snowflake transactions](https://docs.snowflake.com/en/sql-reference/transactions): explicit multi-statement boundaries, AUTOCOMMIT, and the need to roll back the transaction after a statement fails. A statement failure alone does not undo earlier successful statements.
- [ClickHouse transactional support](https://clickhouse.com/docs/concepts/features/operations/insert/transactions): single-block, single-partition insert guarantees and experimental multi-statement transaction requirements. The benchmark's existing cloud service rejected the earlier native transaction probe; that is an observed configuration limit, not a claim about every ClickHouse deployment or future version. A consolidated data model is an untested alternative.
