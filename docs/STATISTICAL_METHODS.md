# Statistical methods and reproduction

The analytical layer reads the active dbt outputs in a PostgreSQL repeatable-read, read-only transaction. A run requires the dbt build and PostgreSQL active pointer to match the explicit CMS manifest ID. Source versions, archive members, URLs, input SHA-256 values, reporting dates, row counts, software versions and output hashes are recorded in the analytical manifest. [Executive findings](FINANCIAL_AND_OPERATIONAL_FINDINGS.md) · [dbt grain and source contracts](DBT.md)

## Reproduce the verified result

Use the warehouse restored or built from CMS manifest `20261127T143538874732Z-a9a7f55a`. This manifest contains cost-report files 2023 and 2024 (6,109 extracted records each), and the August 14, 2025 Care Compare archive (5,381 reference and 117,933 quality rows). The verified PostgreSQL snapshot ID was `1`, with fingerprint `47cf4461eb02d0d0f7d4ef1738b2a79a7078201781da13f7191d9337104c16bb`. Snapshot IDs are assigned by the database. The ingestion manifest and fingerprint identify the portable release. A fresh download can contain CMS revisions. [Source inventory](DATA_SOURCES.md) · [Warehouse load and replay](WAREHOUSE.md)

From the repository root, activate the project virtual environment and configure the libpq connection with `DATABASE_URL` or standard `PG*` variables. Set the schema prefix to the one used for the dbt build. The verified local build used `dbt_phase4_real`.

```sh
python -m pip install -e '.[warehouse,analysis,test]'
export HEALTHCARE_ANALYSIS_RUN="$PWD/data/processed/phase5/cms-2023-2024-replay"
python -m src.analysis \
  --manifest-run-id 20261127T143538874732Z-a9a7f55a \
  --schema-prefix dbt_phase4_real \
  --output-dir "$HEALTHCARE_ANALYSIS_RUN"

python -m pytest
python -m nbconvert --to notebook --execute \
  --ExecutePreprocessor.kernel_name=python3 \
  --output-dir "$HEALTHCARE_ANALYSIS_RUN/notebooks" notebooks/0[1-3]_*.ipynb
```

Use a fresh output directory for each run. The CLI writes a complete run after extraction, calculations and plotting succeed. Launch `jupyter lab` in the same environment to interact with the source notebooks. Each notebook consumes generated result tables and figures from `HEALTHCARE_ANALYSIS_RUN`, so the CLI remains the single calculation path. The verified environment used Python 3.13.5, Pandas 3.1.1, NumPy 2.5.5, SciPy 1.18.1, statsmodels 0.15.0, Matplotlib 3.11.2 and PostgreSQL 16.1. Fonts, numerical backends and library versions can affect rendering or final decimal places.

## Cohorts and metric eligibility

| Analytical view | Unit and date rules | Coverage and exclusions |
| --- | --- | --- |
| Annual descriptive and peer results | One six-character CCN per actual fiscal end year. The annual marts require one unique accepted 350–380 day interval for that hospital/year. The most recent year drives the segment tables. | Annual totals are available-case nominal USD or volumes. Each count reports the valid inputs for that metric. Cross-sectional results span 11 distinct closing intervals in 2023 and 29 in 2024. |
| Exact-window financial contrasts and expense model | Use the most frequent exact start/end pair in the latest year, with date order breaking a tie. This is January 1–December 31, 2024 for the verified run. | This window contains 2,340 of 5,788 FY2024 annual records. Each estimate applies additional complete-case rules. |
| Year-over-year | Hospital and adjacent fiscal end years, with the prior close one day before the current start. One paired difference per CCN in each transition. | Require metric-specific inputs in both periods. Relative change requires a positive prior amount and nonnegative current amount. Compare only the rates themselves for percentage-point change. |
| Quality relationships | One CCN, one measure and the same inclusive start/end dates for fiscal and quality records. Use each measure/window as its own population. | `reported_numeric` preserves numeric zero. Suppressed, unavailable, invalid and absent scores stay missing. Exact, same-year/different-date and unmatched statuses are reported separately. |

The extraction joins the verified annual scorecard to its financial and utilization records on snapshot, CCN and period ID and adds ownership from the hospital dimension. It checks for missing counterparts and reconciles to the annual-period and quality-fact row counts. Python rechecks the annual grain, the six-character identifiers (including leading zeros), the KPI formulas and the presence of scores against published windows and statuses.

Patient-service margin, occupancy and cost intensity use their certified dbt eligibility rules. Their cohort values are ratios of paired sums. A median of facility rates gives each eligible facility equal weight. FY2024 had 225 margin-ineligible rows, 129 without eligible occupancy and 740 without a usable roster. Large positive or negative ratios remain visible in the observed data. Period-end beds describe a cross-section on different closing dates, so the report presents bed tiers and distributions. [KPI dictionary](KPI_DICTIONARY.md)

## Peer and statistical specifications

- **Peers and outliers.** Use CMS roster hospital type crossed with fixed period-end bed tiers of 1–49, 50–149, 150–299 and 300+. These operational categories are independent of the outcomes. Composite cells with an unknown type or bed tier are coverage-only. Benchmarks require at least 25 eligible hospitals for each metric. State is the fiscal filing's reported jurisdiction and ownership is the archived roster classification. The finance bands are below 0%, 0% to below 5%, and at least 5% observed margin. Peer outliers lie outside Q1 − 3×IQR or Q3 + 3×IQR within eligible type-by-bed cells with positive IQR. Flags support filing review. They remain in the observed distributions and carry cost-report lineage in the local outputs.
- **Matched small-hospital contrast.** Compare acute care and critical access hospitals with 1–49 beds in the dominant exact window. The two-sided tie-corrected Mann–Whitney test assesses rank separation. Report rank-biserial `2U/(n₁n₂)−1`, the signed difference in group medians, and a percentile bootstrap interval for that difference. Resample hospitals independently within each type.
- **Paired changes.** Report the median, a paired-hospital percentile bootstrap interval and an exact two-sided sign test on nonzero changes. Zero differences stay in the median and tie count. The test evaluates the balance of positive and negative changes. Export exact base-10 log probabilities to avoid numerical underflow. Apply Holm adjustment to the four comparisons within each observed transition year.
- **Associations.** Use Spearman rank correlation on complete hospital pairs for margin with occupancy and discharges within the dominant window, plus margin and occupancy with each published ED measure in its exact window. Sample sizes and intervals are metric-specific. Use two-sided SciPy rank-test p-values and apply Holm adjustment to the primary association family. Repeat the estimates in acute care as a composition sensitivity. Eligible windows require at least 25 complete pairs and variation in both variables. The rank bootstrap resamples both fields together by facility. The quality measures use equal hospital weight, and their scores remain facility medians or reported percentages.
- **Uncertainty.** Percentile intervals use 1,999 seeded resamples at 95% confidence. These intervals describe conditional variation among comparable reporting facilities under the resampling assumptions. The intervals are pointwise. The archive provides no hospital-system clustering variable and the data can reflect uneven reporting and related facilities.
- **Expense model.** Estimate ordinary least squares for log operating expense with log inpatient days, log period-end beds, hospital type, broad ownership and geography. Require positive expenses, days and beds, usable type and ownership and reported geography. Exclude known above-capacity or zero-capacity days from the model. Report the primary estimates and 95% HC3 intervals. Pool geographic cells under 20 as a single other-jurisdictions level and drop sparse categorical levels when their pooled count stays below 20. Report variance inflation factors and the count of Cook's distances above `4/n`. Repeat on the primary sample's expense 1st–99th percentiles with the same design columns. The adjusted R² is an in-sample log-scale fit statistic. The model describes joint associations, with potential confounding from case mix, labor costs, service mix, local payer rates and shared ownership. The fitted volume coefficients have no causal or predictive interpretation.

## Forecast decision and scenarios

The minimum history rule requires at least 25 facilities with five eligible, contiguous reporting years through the latest year and a stable fiscal close month and day. That would permit a three-period initial fit and two temporal holdout comparisons with a last-observed naive baseline. The verified archive has two fiscal end years and zero facilities meeting the five-period rule. It produced no forecast or forecast accuracy metrics.

Observed scenario inputs use the latest year's paired cohort margin components. The grid applies revenue shocks of −2%, 0%, +2% and +4% and expense shocks of −3%, 0%, +3% and +6%. The zero-shock cell is labeled `observed_baseline`. The other cells are labeled `hypothetical`. Each calculation holds the observed reporting cohort, volume and service mix fixed and applies the two shocks uniformly. Break-even revenue growth for expense shock `e` equals `observed_expense × (1 + e) ÷ observed_revenue − 1`.

## Output inventory

| File in the analytical run | Contents |
| --- | --- |
| `manifest.json`, `summary.json` | Snapshot and source provenance, artifact hashes and versions, exact analysis window, peer comparison, expense fit, forecast gate and scenario basis. |
| `cohort_coverage.csv`, `descriptive_statistics.csv`, `segment_comparisons.csv` | Inclusion/missingness, raw financial line cross-check, distribution summaries, weights and peer benchmarks. |
| `peer_outliers.csv`, `outlier_summary.csv`, `filing_extremes.csv` | Outlier review, screening counts and source references for selected extreme values. |
| `paired_changes.csv`, `year_over_year.csv` | Contiguous facility-level changes and estimated effects for each transition. |
| `quality_source_coverage.csv`, `quality_coverage.csv`, `associations.csv` | Alignment, missingness, exact-window complete cases and association sensitivity. |
| `cost_model.csv`, `scenario_grid.csv`, `figures/` | Expense coefficients, hypothetical results and six publication figures. |

The result tables and executed notebook copies live under the Git-ignored analysis output directory. The source notebooks, report and aggregate report figures are in this repository. [Financial performance notebook](../notebooks/01_financial_performance.ipynb) · [Utilization and quality notebook](../notebooks/02_utilization_and_quality.ipynb) · [Change and scenarios notebook](../notebooks/03_change_and_scenarios.ipynb)
