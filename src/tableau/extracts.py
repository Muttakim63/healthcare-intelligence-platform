"""Write self-contained Tableau Hyper files and independently read their contents."""

import csv
from collections import Counter
from datetime import date

import pandas as pd
from tableauhyperapi import Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName, Telemetry

from .datasets import file_digest

TABLE = TableName("Extract", "Extract")
EXTRACT_PATH = "Data/Extracts"
SQL_TYPES = {"string": SqlType.text(), "real": SqlType.double(), "integer": SqlType.big_int(), "date": SqlType.date()}


def extract_member(name):
    return f"{EXTRACT_PATH}/{name}.hyper"


def _value(value, kind):
    if pd.isna(value):
        return None
    if kind == "date":
        return date.fromisoformat(str(value)[:10])
    return {"string": str, "real": float, "integer": int}[kind](value)


def write_extracts(extracts, directory, runtime_directory):
    (directory / EXTRACT_PATH).mkdir(parents=True)
    (directory / "csv").mkdir()
    checks = {}
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(runtime_directory)}) as process:
        for extract in extracts:
            table = TableDefinition(TABLE, [TableDefinition.Column(field.name, SQL_TYPES[field.kind]) for field in extract.fields])
            values = [tuple(_value(cell, field.kind) for cell, field in zip(row, extract.fields, strict=True))
                      for row in extract.rows.itertuples(index=False, name=None)]
            member = extract_member(extract.name)
            path = directory / member
            with Connection(process.endpoint, path, CreateMode.CREATE) as connection:
                connection.catalog.create_schema(TABLE.schema_name)
                connection.catalog.create_table(table)
                with Inserter(connection, table) as inserter:
                    inserter.add_rows(values)
                    inserter.execute()

            with Connection(process.endpoint, path) as connection:
                actual_schema = connection.catalog.get_table_definition(TABLE)
                if [(column.name, column.type) for column in actual_schema.columns] != [(column.name, column.type) for column in table.columns]:
                    raise ValueError(f"The Hyper schema changed for {extract.name}")
                result = connection.execute_list_query(f"SELECT * FROM {TABLE}")
                actual = Counter(tuple(_value(cell, field.kind) for cell, field in zip(row, extract.fields, strict=True))
                                 for row in result)
                if actual != Counter(values):
                    raise ValueError(f"The Hyper extract did not round-trip for {extract.name}")

            csv_file = directory / "csv" / f"{extract.name}.csv"
            with csv_file.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle, quoting=csv.QUOTE_NONNUMERIC, lineterminator="\n")
                writer.writerow([field.name for field in extract.fields])
                writer.writerows(values)
            checks[extract.name] = {"caption": extract.caption, "grain": extract.grain, "records": len(values),
                                    "fields": [{"name": field.name, "kind": field.kind} for field in extract.fields],
                                    "package_member": member, "hyper_sha256": file_digest(path),
                                    "csv_sha256": file_digest(csv_file), "all_rows_round_tripped": True}
    return checks
