# CMS ingestion runbook

Run from the repository root with Python 3.11–3.13. The downloader and validators use the Python standard library. Network access to official CMS hosts is needed for acquisition.

```sh
# Start with one cost-report catalog year and both current Care Compare extracts.
python -m src.ingestion.cms acquire --start-year 2024 --timeout 45 --retries 2

# After the first successful run, expand to a second catalog year and a dated archive.
python -m src.ingestion.cms acquire --start-year 2023 --end-year 2024 \
  --care-compare-release 2025-08-14 --timeout 60 --retries 2

# Set CMS_MANIFEST to the path printed by a successful acquisition.
python -m src.ingestion.cms replay --manifest "$CMS_MANIFEST"
```

Year bounds are inclusive. A single `--start-year` selects one catalog year. Every row in a selected file is preserved and profiled. Fiscal comparisons use records whose actual fiscal end years are in the requested range. A published catalog year can contain filings ending in adjacent years. Use [source coverage](#read-the-reports) before defining an analytical cohort.

By default the command resolves the current reference and quality releases independently. `--care-compare-release YYYY-MM-DD` selects one official hospitals ZIP by publication date. The ZIP must contain both requested extracts. The available dates are listed in the CMS archive and in the CLI error if the date is absent. Choose a historical snapshot with the measure windows you need. [CMS hospital archives](https://data.cms.gov/provider-data/archived-data/hospitals)

`--data-dir` changes the output root from `data`. `--sample-rows` sets the maximum cleaned rows per input (default 50). `--timeout` sets the HTTP socket timeout. `--retries` sets additional attempts for transient network and HTTP failures, including incomplete downloads. Failed acquisitions exit nonzero and write a failed manifest with the acquired artifact inventory when disk writes are available. Fresh acquisitions can discover a newer CMS release. Use replay for pinned work.

## Verify the snapshot

- `data/raw/manifests/<run_id>.json` records the selected CSVs or ZIP members, source page and identifier, publication date or version, catalog period, observed period range, record count, dictionary artifact and report directory. Artifact entries record requested/resolved URLs, UTC extraction time, original size, SHA-256 and storage encoding. A missing date means CMS did not supply that date in the selected metadata.
- `data/raw/artifacts/<sha256>/` holds the exact CMS bytes for CSVs, catalog JSON, PDFs and ZIPs. CSV and JSON bytes are wrapped in lossless gzip. SHA-256 and byte count refer to the original bytes, which can be checked with `gzip -dc <file.csv.gz> | shasum -a 256`. PDF and ZIP artifacts use their original encoding.
- Replay verifies the digests and byte counts of all artifacts, checks the retrieved dataset counts and observed dates, and writes a new report directory linked to the original manifest. Each cleaned record has an input key, artifact hash and one-based logical CSV record number, excluding the header. For a ZIP the record number is within the member named in the manifest.

## Read the reports

| File | Contents |
| --- | --- |
| `source_coverage.csv` | Raw counts and distinct valid identifiers by input and actual period end year, plus usable-key counts and observed date range. The reference roster has its own snapshot date. |
| `quality_measure_coverage.csv` | Counts by published measure and window, with reported, suppressed, unavailable, inapplicable and invalid score statuses. For measures outside the selected ED pair, numeric and text statuses describe the published token. |
| `validation.json`, `validation_issues.csv` | Per-input null counts for every raw column, exclusive row statuses, issues by type and row-level details for invalid fields, unusual periods and outliers. |
| `duplicate_groups.csv` | Rows in exact fiscal-period, report-number, fiscal-end-year, overlap, roster and quality key groups when detected. Decisions apply to each group. |
| `outlier_bounds.csv` | Screening cutoffs, numeric cohort sizes and counts flagged for review. |
| `provider_join_summary.csv`, `unmatched_hospitals.csv` | Pairwise identity coverage and exact IDs missing from each counterpart source. Includes observed IDs independently of period eligibility. |
| `join_feasibility.csv`, `period_alignment.csv.gz` | Counts and row-level decisions in both directions for the ED measures. Details identify unmatched IDs, missing eligible counterpart periods, end-year mismatches, different date boundaries within the same end year, and exact windows. |
| `data_dictionary.csv`, `samples/*.csv` | Observed headers and bounded cleaned projections with provenance. The samples are deterministic previews in source order. Import `facility_id` and `report_record_number` as text, including when using pandas or Tableau. |

## Filing and quality rules

1. Trim identifier whitespace and standardize six-character ASCII alphanumeric IDs to uppercase. Reject invalid keys from matching. Preserve the original bytes and leading zeros. Identity coverage uses identifiers only. A reference match describes the selected roster vintage.
2. Cost reports are grouped by CCN and exact inclusive fiscal start/end. Treat identical rows as copies. Prefer the file with a catalog-year label matching the fiscal end year, then stable input and record order among identical copies. Conflicting rows for the same period and record numbers reused for different facility-period keys are held for review. The selected PUF has no authoritative filing status or revision time. CMS's separate form instructions distinguish values for as submitted, settlement without audit, settlement with audit, reopening and amendment. Resolving conflicting revisions requires status and revision evidence from the full HCRIS reports. [CMS cost-report form instructions](https://www.cms.gov/files/document/r18p240i.pdf)
3. Report multiple periods ending for the same CCN in the same year. Keep individually valid disjoint periods. Flag inclusive fiscal overlaps and remove them from temporal matching. Flag fiscal durations outside 350–380 days, catalog-versus-actual end-year differences and inpatient days exceeding available bed days for review.
4. Profile null-like tokens across all original columns. Parse published cost numeric fields as decimals, permit signed dollars and flag negative capacity/utilization values. The typed quality projections cover OP-18b in minutes and OP-22 scaled from a percentage to a fraction. A missing score with CMS footnote 1 or 4 is classified as suppressed. Reported values carrying one of those flags retain their score and footnote. Preserve unavailable, inapplicable, invalid and zero outcomes distinctly. [CMS footnote crosswalk](https://data.cms.gov/provider-data/dataset/y9us-9xdf)
5. Screen selected financial metrics by actual fiscal end year and numeric ED scores by exact measure window. Flag values beyond three interquartile ranges from Q1 or Q3 within a cohort of at least 20 observations with a positive IQR. Preserve flagged measurements for review.
6. Period feasibility requires unique source keys and identical CCN, start and end dates. Year equality alone leaves the row classified as a different window. Exact-window counts include eligible structural keys with an unavailable score. A separate count shows exact windows with a reported numeric score. These checks establish data coverage for later analysis.

See [source specifications](DATA_SOURCES.md), [warehouse design](ARCHITECTURE.md) and [verified release counts](VALIDATION.md).
