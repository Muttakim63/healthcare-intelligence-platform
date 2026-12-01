"""Prepare the public extract tables and reconcile their analytical grains."""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import finance as f
from src.analysis.statistics import quality_window_coverage
from src.analysis.warehouse import read_snapshot


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = "string"
    dimension: bool = True
    number_format: str | None = None


@dataclass
class Extract:
    name: str
    caption: str
    grain: str
    fields: tuple[Field, ...]
    rows: pd.DataFrame

    def __post_init__(self):
        self.rows.columns = [field.name for field in self.fields]


PERCENT = "p0.00%"
DOLLARS = "c\"$\"#,##0;(\"$\"#,##0)"
INTEGER = "n#,##0"
QUALITY_LABELS = {"OP_22": "OP-22", "OP_18B": "OP-18b"}
STATUS_LABELS = {
    "reported_numeric": "Reported numeric", "reported_text": "Reported text", "suppressed": "Suppressed",
    "unavailable": "Unavailable", "not_applicable": "Not applicable", "invalid": "Invalid",
}
FIT_LABELS = {
    "exact_window": "Exact dates", "same_end_year_different_window": "Same end year, different dates",
    "different_end_year": "Different end year", "no_fiscal_facility": "No accepted fiscal filing",
}


def measure(name, number_format=None, kind="real"):
    return Field(name, kind, False, number_format)


def file_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _phase5_artifacts(directory, manifest_run_id, release_sha256):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    upstream = manifest["warehouse"]
    if upstream["manifest_run_id"] != manifest_run_id or upstream["snapshot_sha256"] != release_sha256:
        raise ValueError("The Phase 5 results and Tableau extracts must use the same pinned CMS release")
    filenames = ("summary.json", "scenario_grid.csv", "quality_coverage.csv", "associations.csv", "year_over_year.csv")
    for filename in filenames:
        if file_digest(directory / filename) != manifest["artifacts"][filename]["sha256"]:
            raise ValueError(f"The Phase 5 artifact hash changed for {filename}")
    return {"summary": json.loads((directory / "summary.json").read_text(encoding="utf-8")),
            "scenario_grid": pd.read_csv(directory / "scenario_grid.csv"),
            "quality_coverage": pd.read_csv(directory / "quality_coverage.csv"),
            "associations": pd.read_csv(directory / "associations.csv"),
            "year_over_year": pd.read_csv(directory / "year_over_year.csv"),
            "file_sha256": {filename: manifest["artifacts"][filename]["sha256"] for filename in filenames}}


def _quality_and_sql_controls(schema_prefix, expected):
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row

    with psycopg.connect(
        os.environ.get("DATABASE_URL", ""), autocommit=True, connect_timeout=10,
        application_name="healthcare_tableau", row_factory=dict_row,
    ) as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        active = conn.execute("""
            select s.snapshot_id, s.manifest_run_id, s.snapshot_sha256
            from meta.active_snapshot a join meta.snapshot s using (snapshot_id)
        """).fetchone()
        if active is None or any(active[key] != expected[key] for key in active):
            raise ValueError("The active warehouse release changed while preparing the extracts")

        quality = conn.execute(sql.SQL("""
            select facility_id, facility_name, hospital_type, state_code, measure_id, window_start, window_end,
                   score, score_status, sample_count, fiscal_alignment
            from {}
            where snapshot_id = %s
            order by measure_id, window_start, window_end, facility_id
        """).format(sql.Identifier(f"{schema_prefix}_marts", "quality_measure_comparison")),
            (active["snapshot_id"],)).fetchall()

        annual = conn.execute("""
            select fiscal_end_year, count(*) as filings, count(net_patient_revenue) as revenue_filings,
                   sum(net_patient_revenue) as net_patient_revenue, sum(operating_expenses) as operating_expenses,
                   sum(net_income) as net_income, sum(all_class_discharges) as discharges,
                   count(*) filter (where margin_eligible) as margin_filings,
                   sum(net_patient_revenue) filter (where margin_eligible) as margin_revenue,
                   sum(patient_service_income) filter (where margin_eligible) as margin_income,
                   sum(inpatient_days) filter (where occupancy_eligible) as occupied_bed_days,
                   sum(available_bed_days) filter (where occupancy_eligible) as eligible_available_days,
                   sum(total_costs) filter (where cost_per_day_eligible) as paired_day_costs,
                   sum(inpatient_days) filter (where cost_per_day_eligible) as paired_cost_days,
                   sum(total_costs) filter (where cost_per_discharge_eligible) as paired_discharge_costs,
                   sum(all_class_discharges) filter (where cost_per_discharge_eligible) as paired_cost_discharges
            from analytics.v_current_annual_fiscal group by 1 order by 1
        """).fetchall()
        quality_controls = conn.execute("""
            select q.measure_id, q.window_start, q.window_end, count(*) as published,
                   count(q.score) as numeric, count(f.facility_id) as annual_exact,
                   count(q.score) filter (where f.facility_id is not null) as annual_numeric,
                   count(q.score) filter (where f.margin_eligible) as annual_with_margin,
                   count(q.score) filter (where f.occupancy_eligible) as annual_with_occupancy
            from analytics.v_current_quality q
            left join analytics.v_current_annual_fiscal f on q.snapshot_id = f.snapshot_id
                and q.facility_id = f.facility_id and q.window_start = f.fiscal_start and q.window_end = f.fiscal_end
            group by 1, 2, 3 order by 1, 2, 3
        """).fetchall()
        transitions = conn.execute("""
            select n.fiscal_end_year, count(*) as n
            from analytics.v_current_annual_fiscal n
            join analytics.v_current_annual_fiscal p on p.snapshot_id = n.snapshot_id and p.facility_id = n.facility_id
                and p.fiscal_end_year + 1 = n.fiscal_end_year and p.fiscal_end + 1 = n.fiscal_start
            group by 1 order by 1
        """).fetchall()
    return pd.DataFrame.from_records(quality), {"annual": annual, "quality": quality_controls, "transitions": transitions}


def _annual_extract(annual, changes):
    columns = {
        "facility_id": Field("Facility CCN"), "facility_name": Field("Hospital Name"),
        "hospital_label": Field("Hospital and CCN"), "state_code": Field("Filing State"),
        "fiscal_year": Field("Fiscal End Year"), "fiscal_start": Field("Fiscal Start", "date"),
        "fiscal_end": Field("Fiscal End", "date"), "hospital_type": Field("Hospital Type"),
        "ownership": Field("Ownership"), "bed_tier": Field("Bed Tier"),
        "has_contiguous_prior": Field("Comparable Filing"), "margin_band": Field("Margin Band"),
        "net_patient_revenue": measure("Net Patient Revenue", DOLLARS),
        "operating_expenses": measure("Operating Expenses", DOLLARS),
        "net_income": measure("Reported Net Income", DOLLARS),
        "margin_revenue": measure("Eligible Margin Revenue", DOLLARS),
        "patient_service_income": measure("Eligible Patient Service Income", DOLLARS),
        f.MARGIN: measure("Hospital Patient-Service Margin", PERCENT),
        "beds": measure("Period-End Beds", INTEGER), "inpatient_days": measure("Inpatient Days", INTEGER),
        "all_class_discharges": measure("Inpatient Discharges", INTEGER),
        "occupied_bed_days": measure("Eligible Inpatient Days", INTEGER),
        "eligible_available_days": measure("Eligible Available Bed Days", INTEGER),
        f.OCCUPANCY: measure("Hospital Bed Occupancy", PERCENT),
        "paired_day_costs": measure("Eligible Day Costs", DOLLARS), "paired_cost_days": measure("Eligible Cost Days", INTEGER),
        "paired_discharge_costs": measure("Eligible Discharge Costs", DOLLARS),
        "paired_cost_discharges": measure("Eligible Cost Discharges", INTEGER),
        f.COST_DAY: measure("Hospital Cost per Inpatient Day", DOLLARS),
        f.COST_DISCHARGE: measure("Hospital Cost per Discharge", DOLLARS),
        "revenue_change": measure("Contiguous Revenue Change", PERCENT),
        "expense_change": measure("Contiguous Expense Change", PERCENT),
        "margin_change": measure("Margin Change pp", "0.00"), "occupancy_change": measure("Occupancy Change pp", "0.00"),
    }
    keys = ["facility_id", "fiscal_end_year"]
    rows = annual.merge(changes[[*keys, "prior_fiscal_end", *f.CHANGE_METRICS]], on=keys, how="left", validate="one_to_one")
    rows["fiscal_year"] = rows["fiscal_end_year"].astype(str)
    rows["hospital_label"] = rows["facility_name"].fillna("Name unavailable") + " · " + rows["facility_id"]
    rows["has_contiguous_prior"] = np.where(rows["prior_fiscal_end"].notna(), "Contiguous prior year", "No contiguous prior year")
    for key in ("state_code", "hospital_type", "ownership", "bed_tier", "margin_band"):
        rows[key] = rows[key].fillna("Unavailable")
    for target, source, metric in (
        ("margin_revenue", f.REVENUE, f.MARGIN), ("occupied_bed_days", "inpatient_days", f.OCCUPANCY),
        ("eligible_available_days", "available_bed_days", f.OCCUPANCY), ("paired_day_costs", "total_costs", f.COST_DAY),
        ("paired_cost_days", "inpatient_days", f.COST_DAY), ("paired_discharge_costs", "total_costs", f.COST_DISCHARGE),
        ("paired_cost_discharges", "all_class_discharges", f.COST_DISCHARGE),
    ):
        rows[target] = rows[source].where(rows[metric].notna())
    for field in ("margin_change", "occupancy_change"):
        rows[field] *= 100
    return Extract("annual", "Annual hospital finances and operations", "One CCN and actual fiscal end year", tuple(columns.values()), rows[list(columns)].copy()), rows


def _quality_extract(annual, quality):
    keys = ["facility_id", "window_start", "window_end"]
    if quality.duplicated(["measure_id", *keys]).any() or not quality["measure_id"].isin(QUALITY_LABELS).all():
        raise ValueError("Unexpected quality extract measure or duplicate facility/window observation")
    if not quality["facility_id"].map(lambda value: isinstance(value, str)).all() or not quality["facility_id"].str.fullmatch(r"[A-Z0-9]{6}").all():
        raise ValueError("Quality facility CCNs must remain six-character text")
    for key in ("window_start", "window_end"):
        quality[key] = pd.to_datetime(quality[key], errors="raise")
    quality["score"] = pd.to_numeric(quality["score"], errors="raise").astype(float)
    if not quality["score"].notna().eq(quality["score_status"].eq("reported_numeric")).all():
        raise ValueError("Quality numeric values and reported score statuses disagree")
    source_dates = annual[["facility_id", "fiscal_start", "fiscal_end", f.OCCUPANCY, f.MARGIN]].rename(
        columns={"fiscal_start": "window_start", "fiscal_end": "window_end"})
    rows = quality.merge(source_dates, on=keys, how="left", indicator=True, validate="many_to_one")
    rows["has_annual"] = rows["_merge"].eq("both")
    rows["annual_alignment"] = np.where(rows["has_annual"], "Exact annual filing", "No exact annual filing")
    rows["measure"] = rows["measure_id"].map(QUALITY_LABELS)
    rows["source_alignment"] = rows["fiscal_alignment"].map(FIT_LABELS)
    rows["quality_status"] = rows["score_status"].map(STATUS_LABELS)
    if rows[["source_alignment", "quality_status"]].isna().any().any():
        raise ValueError("Unexpected quality alignment or score status")
    rows["op22"] = rows["score"].where(rows["measure_id"].eq("OP_22"))
    rows["op18"] = rows["score"].where(rows["measure_id"].eq("OP_18B"))
    rows["window"] = rows["window_start"].dt.strftime("%Y-%m-%d") + " to " + rows["window_end"].dt.strftime("%Y-%m-%d")
    columns = {
        "facility_id": Field("Facility CCN"), "facility_name": Field("Hospital Name"),
        "state_code": Field("Quality State"), "hospital_type": Field("Hospital Type"),
        "measure": Field("ED Measure"), "window": Field("Measurement Window"),
        "window_start": Field("Window Start", "date"), "window_end": Field("Window End", "date"),
        "source_alignment": Field("Accepted Fiscal Alignment"), "annual_alignment": Field("Annual Window Alignment"),
        "quality_status": Field("Quality Status"), "op22": measure("OP-22 Fraction", PERCENT),
        "op18": measure("OP-18b Minutes", "0.0"), "sample_count": measure("Reported Sample Count", INTEGER),
        f.OCCUPANCY: measure("Matched Hospital Occupancy", PERCENT),
        f.MARGIN: measure("Matched Patient-Service Margin", PERCENT),
    }
    return Extract("quality", "ED measures and exact annual matches", "One CCN, measure and exact measurement window",
                   tuple(columns.values()), rows[list(columns)].copy()), rows


def _scenarios(latest, phase5):
    baseline, grid = f.scenario_grid(latest)
    canonical = phase5["scenario_grid"]
    if (grid["status"].tolist() != canonical["status"].tolist()
            or not np.allclose(grid.select_dtypes("number"), canonical.select_dtypes("number"), rtol=1e-12, atol=1e-12)):
        raise ValueError("The scenario extract differs from the verified Phase 5 analysis")
    for field, value in baseline.items():
        if not np.isclose(value, phase5["summary"]["scenario_basis"][field], rtol=1e-12, atol=1e-12):
            raise ValueError(f"The Phase 5 scenario basis differs for {field}")
    scenario_columns = {
        "status_label": Field("Scenario Status"), "revenue_assumption": Field("Revenue Shock", "real", True, PERCENT),
        "expense_assumption": Field("Expense Shock", "real", True, PERCENT),
        "scenario_revenue_usd": measure("Scenario Revenue", DOLLARS), "scenario_expense_usd": measure("Scenario Expense", DOLLARS),
        "scenario_patient_service_income_usd": measure("Scenario Patient-Service Income", DOLLARS),
        "scenario_margin": measure("Scenario Margin", PERCENT), "margin_change": measure("Scenario Margin Change", PERCENT),
    }
    grid["status_label"] = grid["status"].map({"observed_baseline": "Observed basis", "hypothetical": "Hypothetical"})
    basis_columns = {
        "n_hospitals": measure("Basis Hospitals", INTEGER, "integer"), "observed_revenue_usd": measure("Basis Revenue", DOLLARS),
        "observed_expense_usd": measure("Basis Expense", DOLLARS), "observed_margin": measure("Basis Margin", PERCENT),
    }
    return (
        Extract("scenario_grid", "Revenue and expense sensitivity grid", "One discrete revenue/expense shock combination",
                tuple(scenario_columns.values()), grid[list(scenario_columns)].copy()),
        Extract("scenario_basis", "Fixed observed scenario basis", "One observed margin-eligible latest-year cohort",
                tuple(basis_columns.values()), pd.DataFrame([baseline])[list(basis_columns)].copy()),
        baseline,
    )


def _coverage_extract(annual, quality_windows, inputs, latest_year):
    labels = {"cost_report": "Cost reports", "hospital_reference": "Hospital reference", "hospital_quality": "Care Compare quality"}
    records = [{"Coverage Topic": "Published source inputs", "Coverage Cohort": "Pinned files", "Coverage Category": label,
                "Records": sum(source["expected_rows"] for source in inputs if source["source_name"] == name)}
               for name, label in labels.items()]
    latest = annual.loc[annual["fiscal_end_year"].eq(latest_year)]
    for name, series in (("Patient-service margin", latest[f.MARGIN]), ("Bed occupancy", latest[f.OCCUPANCY])):
        for label, count in (("Eligible", series.notna().sum()), ("Missing or ineligible", series.isna().sum())):
            records.append({"Coverage Topic": "FY KPI inputs", "Coverage Cohort": name,
                            "Coverage Category": label, "Records": int(count)})
    for row in quality_windows.itertuples(index=False):
        label = QUALITY_LABELS[row.measure_id]
        cohorts = {"Numeric exact match": row.numeric_annual_matches, "Suppressed": row.annual_suppressed,
                   "Unavailable": row.annual_unavailable, "Other nonnumeric": row.annual_other_nonnumeric,
                   "No exact quality row": row.annual_no_exact_quality_row}
        records.extend({"Coverage Topic": "Exact-window score availability", "Coverage Cohort": label,
                        "Coverage Category": category, "Records": count} for category, count in cohorts.items())
    fields = (Field("Coverage Topic"), Field("Coverage Cohort"), Field("Coverage Category"), measure("Records", INTEGER, "integer"))
    return Extract("coverage", "Release and score reporting coverage", "One topic, cohort and disposition", fields, pd.DataFrame(records))


def _reconcile(annual, quality_rows, changes, controls):
    for check in controls["annual"]:
        year = check["fiscal_end_year"]
        rows = annual.loc[annual["fiscal_end_year"].eq(year)]
        counts = {"filings": len(rows), "revenue_filings": rows[f.REVENUE].count(), "margin_filings": rows[f.MARGIN].count()}
        totals = {key: rows[column].sum(min_count=1) for key, column in (
            ("net_patient_revenue", f.REVENUE), ("operating_expenses", f.EXPENSE), ("net_income", "net_income"),
            ("discharges", "all_class_discharges"), ("margin_revenue", "margin_revenue"), ("margin_income", "patient_service_income"),
            *((key, key) for key in ("occupied_bed_days", "eligible_available_days", "paired_day_costs", "paired_cost_days",
                                    "paired_discharge_costs", "paired_cost_discharges")),
        )}
        if any(check[key] != value for key, value in counts.items()) or any(
            not np.isclose(np.nan if check[key] is None else float(check[key]), value, rtol=1e-12, atol=1e-8, equal_nan=True)
            for key, value in totals.items()
        ):
            raise ValueError(f"The annual extract does not match the native warehouse controls for FY{year}")
    if len(quality_rows) != sum(row["published"] for row in controls["quality"]):
        raise ValueError("The quality extract does not match the native warehouse row count")
    for check in controls["quality"]:
        rows = quality_rows.loc[quality_rows["measure_id"].eq(check["measure_id"])
                                & quality_rows["window_start"].eq(pd.Timestamp(check["window_start"]))
                                & quality_rows["window_end"].eq(pd.Timestamp(check["window_end"]))]
        numeric = rows["score"].notna()
        values = (len(rows), int(numeric.sum()), int(rows["has_annual"].sum()), int((numeric & rows["has_annual"]).sum()),
                  int((numeric & rows[f.MARGIN].notna()).sum()), int((numeric & rows[f.OCCUPANCY].notna()).sum()))
        fields = ("published", "numeric", "annual_exact", "annual_numeric", "annual_with_margin", "annual_with_occupancy")
        if values != tuple(check[field] for field in fields):
            raise ValueError(f"The quality extract does not match the native warehouse controls for {check['measure_id']}")
    if changes.groupby("fiscal_end_year").size().to_dict() != {row["fiscal_end_year"]: row["n"] for row in controls["transitions"]}:
        raise ValueError("The extract's contiguous fiscal transitions do not match the warehouse")


def build_datasets(schema_prefix, manifest_run_id, phase5_run):
    incoming = read_snapshot(schema_prefix, manifest_run_id)
    annual = f.prepare_annual(incoming.annual)
    phase5 = _phase5_artifacts(phase5_run, manifest_run_id, incoming.provenance["snapshot_sha256"])
    quality, controls = _quality_and_sql_controls(schema_prefix, incoming.provenance)
    latest_year = int(annual["fiscal_end_year"].max())
    latest = annual.loc[annual["fiscal_end_year"].eq(latest_year)]
    changes = f.paired_changes(annual)
    annual_table, annual_rows = _annual_extract(annual, changes)
    quality_table, quality_rows = _quality_extract(annual, quality)
    windows = quality_window_coverage(annual, incoming.quality_coverage)
    if windows.groupby("measure_id").size().ne(1).any() or set(windows["measure_id"]) != set(QUALITY_LABELS):
        raise ValueError("This workbook requires one published window for each of the two supported ED measures")
    phase5_windows = phase5["quality_coverage"]
    compare = ["measure_id", "exact_annual_matches", "numeric_annual_matches", "annual_hospitals_with_window"]
    if not windows[compare].reset_index(drop=True).equals(phase5_windows[compare].reset_index(drop=True)):
        raise ValueError("Quality alignment counts differ from the Phase 5 run")
    grid, basis, baseline = _scenarios(latest, phase5)
    audit = _coverage_extract(annual, windows, incoming.provenance["source_inputs"], latest_year)
    _reconcile(annual_rows, quality_rows, changes, controls)
    return (annual_table, quality_table, grid, basis, audit), incoming.provenance, controls, {
        "valid_years": sorted(annual_rows["fiscal_year"].unique()), "latest_year": latest_year,
        "phase5": phase5, "scenario_baseline": baseline, "quality_windows": windows,
    }
