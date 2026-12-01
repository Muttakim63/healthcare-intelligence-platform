"""Reauthor a workbook from a verified Phase 6 package without accessing PostgreSQL."""

import hashlib
import json
from zipfile import ZipFile

import pandas as pd
from lxml import etree
from tableauhyperapi import Connection, HyperProcess, Telemetry

from .datasets import Extract, Field, _phase5_artifacts, file_digest
from .extracts import EXTRACT_PATH, SQL_TYPES, TABLE, _value, extract_member

EXTRACT_NAMES = ("annual", "quality", "scenario_grid", "scenario_basis", "coverage")


def recover_sources(backup, validation, release, phase5_run, directory, runtime):
    manifest = json.loads(validation.read_text(encoding="utf-8"))
    upstream = manifest["warehouse"]
    if upstream["manifest_run_id"] != release or file_digest(backup) != manifest["workbook"]["package_sha256"]:
        raise ValueError("The saved validation record must identify this exact CMS package and release")
    phase5 = _phase5_artifacts(phase5_run, release, upstream["snapshot_sha256"])
    if phase5["file_sha256"] != manifest["phase5_artifact_sha256"]:
        raise ValueError("The Phase 5 inputs do not match the original validated workbook")

    expected_hyper = {extract_member(name) for name in EXTRACT_NAMES}
    zip_hashes = manifest["workbook"]["zip_members_sha256"]
    (directory / EXTRACT_PATH).mkdir(parents=True)
    with ZipFile(backup) as archive:
        workbooks = [name for name in archive.namelist() if name.endswith(".twb") and "/" not in name]
        if len(workbooks) != 1 or sorted(archive.namelist()) != sorted(expected_hyper | set(workbooks)):
            raise ValueError("The original package must contain its workbook and the five validated extracts")
        source_xml = archive.read(workbooks[0])
        if hashlib.sha256(source_xml).hexdigest() != zip_hashes[workbooks[0]]:
            raise ValueError("The original workbook XML checksum changed")
        old_root = etree.fromstring(source_xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
        for member in sorted(expected_hyper):
            data = archive.read(member)
            if hashlib.sha256(data).hexdigest() != zip_hashes[member]:
                raise ValueError(f"Extract checksum changed in the original package for {member}")
            (directory / member).write_bytes(data)

    extracts, checks = [], {}
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(runtime)}) as process:
        for name in EXTRACT_NAMES:
            original = manifest["extracts"][name]
            member = extract_member(name)
            old_source = old_root.find(f"datasources/datasource[@name='federated.{name}']")
            fields = []
            for spec in original["fields"]:
                column = old_source.find(f"column[@name='[{spec['name']}]']")
                if column is None or column.find("calculation") is not None or column.get("datatype") != spec["kind"]:
                    raise ValueError(f"The verified physical field metadata is inconsistent for {spec['name']}")
                fields.append(Field(spec["name"], spec["kind"], column.get("role") == "dimension", column.get("default-format")))

            path = directory / member
            with Connection(process.endpoint, path) as connection:
                table = connection.catalog.get_table_definition(TABLE)
                actual = [(column.name.unescaped, column.type) for column in table.columns]
                expected = [(field.name, SQL_TYPES[field.kind]) for field in fields]
                if actual != expected:
                    raise ValueError(f"The physical schema changed for {name}")
                rows = connection.execute_list_query(f"SELECT * FROM {TABLE}")
            if len(rows) != original["records"] or file_digest(path) != original["hyper_sha256"]:
                raise ValueError(f"The recovered extract failed its count or byte-for-byte checksum for {name}")
            data = pd.DataFrame(
                (tuple(_value(value, field.kind) for value, field in zip(row, fields, strict=True)) for row in rows),
                columns=[field.name for field in fields],
            )
            extracts.append(Extract(name, original["caption"], original["grain"], tuple(fields), data))
            checks[name] = {key: value for key, value in original.items() if key != "csv_sha256"}
            checks[name]["source_bytes_preserved"] = True

    years = sorted(extracts[0].rows["Fiscal End Year"].unique())
    context = {"valid_years": years, "latest_year": int(years[-1]), "phase5": phase5,
               "scenario_baseline": manifest["scenario_basis"]}
    return tuple(extracts), upstream, manifest["warehouse_control_totals"], context, checks
