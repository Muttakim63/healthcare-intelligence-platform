"""Produce a reproducible Phase 5 analysis of a pinned CMS warehouse release."""

import argparse
import hashlib
import json
import os
import platform
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import finance, statistics
from .warehouse import read_snapshot


def _sha256(file: Path) -> str:
    with file.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Unexpected JSON value {type(value)}")


def _write_json(path, payload):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False, default=_json_value)
        handle.write("\n")


def run(manifest_run_id: str, schema_prefix: str, output: Path) -> dict:
    from .charts import render_figures

    if output.exists() or output.is_symlink():
        raise ValueError(f"Choose a new output directory. Already exists at {output}")
    incoming = read_snapshot(schema_prefix, manifest_run_id)
    annual = finance.prepare_annual(incoming.annual)
    year = int(annual["fiscal_end_year"].max())
    latest = annual.loc[annual["fiscal_end_year"].eq(year)]
    anchor = statistics.dominant_window(latest)
    anchor_rows = statistics.exact_window(latest, *anchor)
    windows = statistics.quality_window_coverage(annual, incoming.quality_coverage)
    changes = finance.paired_changes(annual)
    peer_flags, flag_summary = finance.peer_outliers(latest)
    scenario_basis, scenarios = finance.scenario_grid(latest)
    cost_model, terms = statistics.cost_driver_model(anchor_rows)
    summary = {
        "latest_fiscal_end_year": year, "latest_hospitals": len(latest), "anchor_start": anchor[0], "anchor_end": anchor[1],
        "anchor_hospitals": len(anchor_rows), "observed_cms_release": incoming.provenance["manifest_run_id"],
        "small_hospital_margin_comparison": statistics.small_hospital_margin_comparison(anchor_rows),
        "cost_model": cost_model, "forecast_history": finance.forecast_history(annual),
        "forecast_status": "not_estimated", "scenario_basis": scenario_basis,
    }
    tables = {
        "cohort_coverage": finance.cohort_coverage(annual),
        "descriptive_statistics": finance.descriptive_statistics(annual),
        "segment_comparisons": finance.segment_comparisons(latest),
        "peer_outliers": peer_flags, "outlier_summary": flag_summary, "filing_extremes": finance.filing_extremes(annual),
        "paired_changes": changes, "year_over_year": statistics.year_over_year_estimates(changes),
        "quality_source_coverage": incoming.quality_coverage, "quality_coverage": windows,
        "associations": statistics.association_estimates(annual, anchor, windows),
        "cost_model": terms, "scenario_grid": scenarios,
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".phase5-") as temporary:
        directory = Path(temporary) / "results"
        directory.mkdir()
        counts = {}
        for name, frame in tables.items():
            filename = f"{name}.csv"
            frame.to_csv(directory / filename, index=False, float_format="%.15g", date_format="%Y-%m-%d", lineterminator="\n")
            counts[filename] = len(frame)
        _write_json(directory / "summary.json", summary)
        render_figures(tables, summary, directory / "figures")

        artifacts = {}
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                relative = path.relative_to(directory).as_posix()
                artifacts[relative] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
                if relative in counts:
                    artifacts[relative]["records"] = counts[relative]
        source = Path(__file__).parent
        provenance = {
            "executed_at_utc": datetime.now(UTC), "warehouse": incoming.provenance,
            "parameters": {"bed_tiers": finance.BED_TIERS, "minimum_peer_n": finance.MIN_PEERS,
                           "bootstrap_resamples": statistics.RESAMPLES, "bootstrap_seed": statistics.SEED,
                           "confidence_level": statistics.CONFIDENCE_LEVEL},
            "software": {"python": platform.python_version(), **{
                name: version(name) for name in ("numpy", "pandas", "scipy", "statsmodels", "matplotlib", "psycopg")
            }},
            "analysis_code_sha256": {f"src/analysis/{path.name}": _sha256(path) for path in sorted(source.glob("*.py"))},
            "artifacts": artifacts,
        }
        _write_json(directory / "manifest.json", provenance)
        if output.exists() or output.is_symlink():
            raise ValueError(f"Output directory was created during analysis at {output}")
        directory.rename(output)
    return provenance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-run-id", required=True, help="CMS manifest ID captured by the active dbt build")
    parser.add_argument("--schema-prefix", default=os.environ.get("DBT_TARGET_SCHEMA", "dbt_healthcare"),
                        help="dbt target schema prefix")
    parser.add_argument("--output-dir", type=Path, help="New directory for the analytical tables, charts and manifest")
    args = parser.parse_args()
    try:
        import psycopg
    except ModuleNotFoundError:
        parser.exit(1, "Install the project warehouse and analysis dependencies before connecting to PostgreSQL.\n")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output_dir or Path("data", "processed", "phase5", stamp)
    try:
        provenance = run(args.manifest_run_id, args.schema_prefix, output)
    except (OSError, ValueError, psycopg.Error) as error:
        parser.exit(1, f"Phase 5 analysis failed. {error}\n")
    count = provenance["warehouse"]["row_counts"]["annual_scorecard"]
    print(f"Analyzed {count:,} annual scorecard rows from CMS release {args.manifest_run_id}.")
    print(f"Saved verified inputs, result tables and charts under {output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
