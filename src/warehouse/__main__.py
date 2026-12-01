"""Initialize, load and query the local CMS PostgreSQL warehouse."""

import argparse
import csv
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from src.ingestion.artifacts import IngestionError
from src.ingestion.reports import write_json

LOGGER = logging.getLogger(__name__)
SQL_ROOT = Path(__file__).resolve().parents[2] / "sql"
INIT_SCRIPTS = ("00_create_schemas.sql", "01_warehouse_tables.sql", "02_warehouse_models.sql")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Apply the PostgreSQL schema, indexes and warehouse views")
    load = commands.add_parser("load", help="Validate and transactionally load a completed CMS manifest")
    load.add_argument("--manifest", type=Path, required=True)
    load.add_argument("--data-dir", type=Path, default=Path("data"))
    load.add_argument("--activate", action="store_true", help="Switch the active analytics views to this snapshot")
    commands.add_parser("test", help="Run SQL assertions against the active snapshot")
    query = commands.add_parser("query", help="Execute analytical queries and save CSV results and EXPLAIN plans")
    query.add_argument("--output-dir", type=Path, help="New directory for results (defaults to a dated run directory)")
    return parser


def _run_script(conn, path: Path):
    from psycopg import Error

    try:
        return conn.execute(path.read_text(encoding="utf-8"))
    except Error as error:
        raise IngestionError(f"{path.relative_to(SQL_ROOT)}: {error}") from error


def _run_queries(conn, target: Path) -> dict:
    if target.exists():
        raise IngestionError(f"Output directory already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".queries-") as temporary, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        row = conn.execute("""
            SELECT s.snapshot_id, s.manifest_run_id, s.snapshot_sha256, current_setting('server_version')
            FROM meta.active_snapshot AS a
            JOIN meta.snapshot AS s USING (snapshot_id)
        """).fetchone()
        if row is None:
            raise IngestionError("Load a CMS snapshot before executing analytical queries")
        snapshot_id, manifest_run_id, snapshot_sha, server_version = row
        directory = Path(temporary) / "results"
        directory.mkdir()
        summary = {
            "snapshot_id": snapshot_id, "manifest_run_id": manifest_run_id,
            "snapshot_sha256": snapshot_sha, "server_version": server_version,
            "executed_at_utc": datetime.now(UTC).isoformat(), "query_rows": {}, "plans": [],
        }
        for path in sorted((SQL_ROOT / "queries").glob("*.sql")):
            with _run_script(conn, path) as cursor, (directory / f"{path.stem}.csv").open(
                "w", encoding="utf-8", newline="",
            ) as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow(column.name for column in cursor.description)
                count = 0
                for count, result in enumerate(cursor, start=1):
                    writer.writerow(result)
                summary["query_rows"][path.stem] = count
                LOGGER.info("%s: %s rows", path.name, count)
        for path in sorted((SQL_ROOT / "explain").glob("*.sql")):
            with _run_script(conn, path) as cursor:
                plan = "\n".join(row[0] for row in cursor)
            filename = f"explain_{path.stem}.txt"
            (directory / filename).write_text(plan + "\n", encoding="utf-8")
            summary["plans"].append(filename)
        write_json(directory / "run_summary.json", summary)
        directory.rename(target)
    return summary


def main() -> int:
    args = _parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        import psycopg
        from .load import load_snapshot
    except ModuleNotFoundError as error:
        LOGGER.error("Missing %s. Install the project warehouse dependencies.", error.name)
        return 1

    try:
        with psycopg.connect(
            os.environ.get("DATABASE_URL", ""), autocommit=True, connect_timeout=10,
            application_name="healthcare_warehouse",
        ) as conn:
            if args.command == "init":
                for name in INIT_SCRIPTS:
                    with _run_script(conn, SQL_ROOT / name):
                        LOGGER.info("Applied %s", name)
            elif args.command == "load":
                print(json.dumps(load_snapshot(conn, args.data_dir, args.manifest, activate=args.activate), indent=2))
            elif args.command == "test":
                with conn.transaction():
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    for path in sorted((SQL_ROOT / "tests").glob("*.sql")):
                        with _run_script(conn, path):
                            print(f"PASS {path.name}")
            else:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
                target = args.output_dir or Path("data", "processed", "warehouse", stamp)
                summary = _run_queries(conn, target)
                print(f"Saved {len(summary['query_rows'])} query results and {len(summary['plans'])} plans to {target}")
    except (psycopg.Error, IngestionError, OSError, ValueError) as error:
        LOGGER.error("%s", error)
        return 1
    except KeyboardInterrupt:
        LOGGER.error("Warehouse operation interrupted")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
