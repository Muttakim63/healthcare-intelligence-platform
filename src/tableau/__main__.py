"""Build a local Tableau Public workbook package from the pinned CMS warehouse."""

import argparse
import hashlib
import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

PACKAGE_NAME = "Healthcare Operations and Financial Intelligence"
TABLEAU_26_3_SHA256 = "0379da3a9c6e2d035be5112aad0d08b0c9d0476ef36917189a31ae4f7e76eac1"


def _json_value(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Unexpected value in validation metadata {type(value)}")


def build(schema_prefix, release, phase5_run, xsd, output, *, reuse_package=None, source_validation=None):
    from lxml import etree

    from .datasets import build_datasets, file_digest
    from .extracts import write_extracts
    from .workbook import compile_workbook, validate_workbook

    if output.exists() or output.is_symlink():
        raise ValueError(f"Choose a new output directory. Already exists at {output}")
    if file_digest(xsd) != TABLEAU_26_3_SHA256:
        raise ValueError("The XSD must match the published Tableau 2026.3.0 schema checksum")
    if (reuse_package is None) != (source_validation is None):
        raise ValueError("Supply both the original package and its validation record to preserve extracts")
    name = PACKAGE_NAME + (" - Desktop Repair" if reuse_package else "")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".tableau-") as temp:
        runtime = Path(temp)
        results = runtime / "results"
        results.mkdir()
        if reuse_package:
            from .repair import recover_sources

            extracts, provenance, controls, context, checks = recover_sources(
                reuse_package, source_validation, release, phase5_run, results, runtime,
            )
        else:
            extracts, provenance, controls, context = build_datasets(schema_prefix, release, phase5_run)
            checks = write_extracts(extracts, results, runtime)

        book_file = results / f"{name}.twb"
        book = compile_workbook(extracts, context)
        book.write(str(book_file), encoding="UTF-8", pretty_print=True, xml_declaration=True)
        structure = validate_workbook(etree.parse(str(book_file)), xsd, extracts)
        package = results / f"{name}.twbx"
        members = {book_file.name: file_digest(book_file), **{
            check["package_member"]: check["hyper_sha256"] for check in checks.values()
        }}
        with ZipFile(package, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
            for member in members:
                archive.write(results / member, member)
        with ZipFile(package) as archive:
            if sorted(archive.namelist()) != sorted(members) or archive.testzip() is not None:
                raise ValueError("The TWBX has missing, unexpected or damaged package members")
            for member, digest in members.items():
                if hashlib.sha256(archive.read(member)).hexdigest() != digest:
                    raise ValueError(f"The packaged copy changed for {member}")

        manifest = {
            "built_at_utc": datetime.now(UTC), "warehouse": provenance,
            "phase5_artifact_sha256": context["phase5"]["file_sha256"],
            "warehouse_control_totals": controls,
            "scenario_basis": context["scenario_baseline"],
            "workbook": {**structure, "public_xsd_sha256": file_digest(xsd), "zip_members_sha256": members,
                         "package": package.name, "package_sha256": file_digest(package), "package_bytes": package.stat().st_size,
                         "desktop_open_verified": False, "visual_render_verified": False, "published": False},
            "extracts": checks, "software": {name: version(name) for name in ("tableauhyperapi", "lxml", "psycopg", "pandas")},
        }
        if reuse_package:
            manifest["reused_package_sha256"] = file_digest(reuse_package)
        with (results / "validation.json").open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, sort_keys=True, default=_json_value, allow_nan=False)
            handle.write("\n")
        if output.exists() or output.is_symlink():
            raise ValueError(f"Output directory was created during the Tableau build at {output}")
        results.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-run-id", required=True)
    parser.add_argument("--schema-prefix", default=os.environ.get("DBT_TARGET_SCHEMA", "dbt_healthcare"))
    parser.add_argument("--phase5-run", required=True, type=Path, help="Verified Phase 5 output directory")
    parser.add_argument("--xsd", required=True, type=Path, help="Published Tableau 2026.3.0 workbook schema")
    parser.add_argument("--reuse-package", type=Path, help="Original verified TWBX whose Hyper bytes are preserved")
    parser.add_argument("--source-validation", type=Path, help="Manifest from the verified original Tableau build")
    parser.add_argument("--output-dir", type=Path, help="New local output directory")
    args = parser.parse_args()
    try:
        import psycopg
        from lxml import etree
        from tableauhyperapi import HyperException
    except ModuleNotFoundError as error:
        parser.exit(1, f"Missing {error.name}. Install the warehouse, analysis and tableau extras.\n")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output_dir or Path("data", "processed", "tableau", stamp)
    try:
        manifest = build(args.schema_prefix, args.manifest_run_id, args.phase5_run, args.xsd, output,
                         reuse_package=args.reuse_package, source_validation=args.source_validation)
    except (KeyError, OSError, ValueError, psycopg.Error, HyperException, etree.LxmlError) as error:
        parser.exit(1, f"Tableau build failed. {error}\n")
    workbook = manifest["workbook"]
    print(f"Built {len(workbook['dashboards'])} dashboards and {len(workbook['worksheets'])} worksheets on {len(manifest['extracts'])} Hyper files.")
    print(f"Workbook package: {output / workbook['package']}")
    print("Native references, schema projection, ZIP and Hyper checks passed. Confirm opening and rendering in Tableau Desktop.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
