# PostgreSQL warehouse runbook

The warehouse loads a complete CMS manifest produced by the [file ingestion CLI](INGESTION.md). Use the pinned two-year archive for the SQL study, or choose another complete manifest and explicitly activate it.

## Initialize and load

Install the warehouse Python dependencies with `python -m pip install -e '.[warehouse,test]'`. Start the PostgreSQL instance in [the local setup](../README.md), or use an existing PostgreSQL 16+ database dedicated to the project. The database role needs permission to create the project schemas and write their tables. Set the standard libpq environment variables `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and, when required, `PGPASSWORD`. The CLI also accepts `DATABASE_URL` from the environment. Set `CMS_MANIFEST` to the path printed by a successful acquisition or offline replay.

```sh
python -m src.warehouse init
python -m src.warehouse load --manifest "$CMS_MANIFEST"
python -m src.warehouse test
python -m src.warehouse query
```

Compose runs the numbered initialization files on a fresh volume. The `init` command applies the same files to an existing project database and can be rerun. `query` saves 14 CSV outputs, three execution plans and a summary in a dated folder under `data/processed/warehouse`. `--output-dir` selects a new result directory. All queries in one batch read the same active snapshot through a read-only, repeatable-read transaction.

The first successful load activates its snapshot. Subsequent loads retain their own dimensions, staging rows and facts. Add `--activate` when the analytical views should switch to the supplied manifest. An equivalent replay is reported as `skipped`, with a new audit entry and the same populated snapshot. Use these queries to audit the selected version.

```sql
SELECT s.snapshot_id, s.manifest_run_id, s.first_catalog_year, s.last_catalog_year, a.activated_at
FROM meta.active_snapshot AS a
JOIN meta.snapshot AS s USING (snapshot_id);

SELECT run_id, manifest_filename, started_at, finished_at, status, snapshot_id, error
FROM meta.ingestion_run
ORDER BY started_at DESC;

SELECT *
FROM meta.v_input_reconciliation
ORDER BY snapshot_id, input_key;
```

## Storage and transaction boundaries

The loader verifies the ingestion manifest hashes, file inventory and observed period ranges before publication. It reads each data-bearing CSV or ZIP member in full. The raw partitions retain the original header-keyed string values in JSONB, including empty strings, leading zeros and suppression text. The raw input table retains header order. The downloaded artifacts retain CSV byte formatting and archive metadata.

A raw input is keyed by source, original artifact SHA-256 and ZIP member. Reused raw data can support multiple warehouse snapshots. The warehouse snapshot fingerprint includes the declared years, pinned dataset metadata, original byte hashes and dictionary hashes. Replay-only metadata such as an execution timestamp or report path has no effect on the fingerprint. A transaction-scoped advisory lock serializes warehouse loads. Raw inserts, typed staging, dimensions, facts, row reconciliation and active selection commit together. Audit attempts start outside that transaction. Failure rolls back warehouse changes and records the error on the audit row. A terminated client can leave a `running` audit row while PostgreSQL rolls back its open transaction.

The loader uses Psycopg `COPY FROM STDIN` in the same transaction, then runs `ANALYZE` on the analytical and staging tables. [Psycopg COPY and transaction behavior](https://www.psycopg.org/psycopg3/docs/basic/copy.html)
