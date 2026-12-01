# Hospital financial and operational findings

The analysis uses the 2023–2024 CMS Hospital Provider Cost Report files and the August 14, 2025 Care Compare archive. The pinned warehouse has 9,098 selected annual filings, with up to one filing per hospital per fiscal end year. Dollar amounts are nominal USD. [Source inventory](DATA_SOURCES.md) · [Methods and reproduction](STATISTICAL_METHODS.md)

## Executive findings

- **FY2024 patient-service operations ran a $35.98 billion aggregate deficit** among the 5,563 hospitals with comparable revenue and expense inputs. The revenue-weighted margin was **−2.49%**, the hospital median was **−1.56%**, and 3,017 of those hospitals (54.2%) reported a negative margin.
- **Comparable hospitals improved year over year.** Among 3,088 hospitals with contiguous filings and two valid margins, the median improvement was **1.43 percentage points** (95% CI 1.20–1.66). The FY2024 cross-section also included 2,607 hospitals outside the contiguous comparison cohort.
- **Occupancy had the strongest observed relationship with ED visit duration.** Spearman ρ was **0.645** (95% CI 0.597–0.688, n=670) for matched October 2023–September 2024 filings. The association remained positive within acute care (ρ=0.612, n=467). Shared demand, service mix and reporting selection can influence these estimates.
- **Expense pressure is material in a static sensitivity analysis.** A hypothetical 3% expense increase with flat net patient revenue changes the FY2024 paired-cohort margin from −2.49% to **−5.57%**. The archive contains two compatible fiscal years, so the analysis uses scenarios for planning.

## Observed financial and utilization performance

| Metric | FY ending 2023 | FY ending 2024 |
| --- | ---: | ---: |
| Full-length annual filings | 3,310 | 5,788 |
| Reported net patient revenue | $769.25B (n=3,223) | $1,439.59B (n=5,570) |
| Reported operating expense | $801.41B (n=3,271) | $1,499.95B (n=5,714) |
| Reported net income | $54.32B (n=3,267) | $107.13B (n=5,709) |
| Weighted patient-service margin | −2.92% (n=3,221) | −2.49% (n=5,563) |
| Median hospital patient-service margin | −2.12% (n=3,221) | −1.56% (n=5,563) |
| Weighted bed occupancy | 65.36% (n=3,248) | 67.00% (n=5,659) |
| Reported all-class inpatient discharges | 19.13M (n=3,261) | 33.38M (n=5,689) |
| Weighted all-service cost per inpatient day | $6,098 (n=3,248) | $6,206 (n=5,660) |
| Weighted all-service cost per discharge | $33,475 (n=3,261) | $35,528 (n=5,689) |

Revenue, expense and net income totals each use their own reporting cohort. The FY2024 weighted margin uses $1,443.03B of revenue and $1,479.00B of operating expenses on the same eligible rows. The financial statement's G-3 line 5 agrees with the component-based patient-service income to within $1 on all 8,784 comparable filings across both years. Positive aggregate net income can coexist with a patient-service deficit because the two measures use different financial statement lines and scopes. Cost intensity divides reported all-service cost by inpatient activity. [KPI dictionary](KPI_DICTIONARY.md)

### Peers, geography and financial performance

- **Size and operating performance.** Median FY2024 occupancy rose from 33.2% among hospitals with 1–49 beds (2,495 eligible) to 75.0% among those with 300 or more beds (708 eligible). Among hospitals with both measures, median occupancy was 48.1% in the negative-margin cohort (n=2,985) and 65.0% in the 5%-or-higher cohort (n=1,825). Their median all-service cost per discharge was $47,367 (n=2,998) and $27,616 (n=1,837), respectively. These cohorts differ in size, service mix and roster type.
- **Type within a comparable window.** Among hospitals with 1–49 beds and an exact calendar-2024 filing, median margin was +1.86% for acute care (n=289) and −5.39% for critical access (n=491). The acute-minus-critical-access median gap was **+7.26 percentage points** (95% CI 4.93–10.22). The Mann–Whitney rank comparison gave a rank-biserial effect of **0.278** (two-sided p=8.66×10⁻¹¹). Acute and critical access hospitals can still differ in their service and reimbursement contexts.
- **Ownership and geography.** Median margin was +6.44% for proprietary facilities (n=960) and −1.59% for private voluntary nonprofits (n=2,186). Across the 46 jurisdictions with at least 25 eligible hospitals, FY2024 median margins ranged from −13.86% in Kansas (n=142) to +9.96% in Utah (n=52). The geography comparison reflects the current mix of observed hospitals.

![FY2024 margin by CMS roster type with eligible counts, facility medians, interquartile ranges and weighted margins](figures/findings/margin_by_type.png)

![Five lowest and five highest jurisdiction medians among FY2024 groups with at least 25 hospitals](figures/findings/margin_by_state.png)

### Expense drivers and unusual filings

The calendar-2024 expense model included 2,050 hospitals with eligible operating expense, inpatient volume, beds and reported roster attributes. With days, beds, type, ownership and geography in the same model, the observed log–log coefficients were **0.341 for inpatient days** (95% HC3 CI 0.277–0.405) and **0.425 for beds** (0.335–0.515). When the smallest and largest expense percentiles were omitted, coefficients were 0.353 and 0.367, respectively (n=2,008). The primary adjusted R² was 0.874 on the fitted log-expense sample. Volume predictor VIFs were 10.68 and 10.89, so the separate day and bed coefficients are sensitive to correlated measures of scale. The influence screen also flagged 125 rows at Cook’s distance above 4/n. The model supports expense review and hypothesis generation.

FY2024 type-by-bed benchmarks flagged **121 of 4,793** assessed margins, **132 of 4,913** assessed cost-per-day values and **205 of 4,941** assessed cost-per-discharge values. The fiscal-year extremes include a 2023 filing with $1 of reported patient revenue and $129.89M of operating expenses, and a 2024 filing with $182.04M in reported all-service cost, eight inpatient days and one inpatient discharge. A small denominator can dominate a facility ratio even when it passes the eligibility rules. The published estimates retain these reports. The local review tables contain filing references and source components for follow-up.

![Volume and bed coefficients with HC3 intervals for the primary expense model and its expense-tail sensitivity](figures/findings/cost_drivers.png)

## Observed same-hospital change

There were 3,181 contiguous hospital transitions between fiscal end years 2023 and 2024. The prior closing date had to precede the next start by one day. Each statistic uses the intersection with valid inputs in both periods.

| Measure | Valid pairs | Median change | 95% bootstrap CI | Holm-adjusted sign p |
| --- | ---: | ---: | ---: | ---: |
| Net patient revenue | 3,088 | +8.06% | +7.77% to +8.36% | <10⁻³⁰⁰ |
| Operating expense | 3,140 | +6.27% | +6.00% to +6.53% | <10⁻³⁰⁰ |
| Patient-service margin | 3,088 | +1.43 pp | +1.20 to +1.66 pp | 8.87×10⁻³⁰ |
| Bed occupancy | 3,110 | +0.54 pp | +0.38 to +0.73 pp | 5.95×10⁻⁸ |

These paired estimates describe reporting hospitals with compatible filings in both years. The different annual cohort sizes make cross-sectional total income or expense an unsuitable growth calculation.

![Paired median changes in revenue, expense, margin and occupancy with eligible counts and 95% intervals](figures/findings/paired_changes.png)

## Observed quality relationships and reporting coverage

| CMS measure and exact dates | Annual hospitals with those dates | Matched quality rows | Numeric observations | No exact quality row |
| --- | ---: | ---: | ---: | ---: |
| OP-22 · Jan 1–Dec 31, 2023 | 2,362 | 1,808 | 1,477 (62.5% of window cohort) | 554 |
| OP-18b · Oct 1, 2023–Sep 30, 2024 | 864 | 777 | 677 (78.4% of window cohort) | 87 |

For OP-22, 329 of the matched rows were unavailable and two were suppressed. For OP-18b, 99 were unavailable and one was suppressed. The median reported OP-22 score was 1% and the median reported OP-18b facility score was 146 minutes. Exact-window hospitals with and without a numeric score had different median margins. Those medians were −2.13% and +2.13% for OP-22 (n=1,473 and 848) and −3.76% and −8.98% for OP-18b (n=665 and 148). The estimates therefore describe distinct reporting subsets.

| Exact-window association | Complete pairs | Spearman ρ (95% CI) | Holm-adjusted p |
| --- | ---: | ---: | ---: |
| Margin with OP-22 | 1,473 | −0.076 (−0.127 to −0.026) | 0.00347 |
| Occupancy with OP-22 | 1,469 | +0.328 (+0.280 to +0.374) | 1.54×10⁻³⁷ |
| Margin with OP-18b | 665 | +0.126 (+0.048 to +0.198) | 0.00229 |
| Occupancy with OP-18b | 670 | +0.645 (+0.597 to +0.688) | 3.80×10⁻⁷⁹ |

In acute care, the OP-22 occupancy association attenuated to 0.161 (95% CI 0.102–0.220, n=1,106). The OP-18b margin association attenuated to 0.028 (95% CI −0.070–0.121, n=464). In the separate calendar-2024 financial cohort, margin correlated with occupancy (ρ=0.266, 95% CI 0.223–0.305, n=2,284) and discharge volume (ρ=0.151, 95% CI 0.111–0.193, n=2,294). Among acute care hospitals those finance–utilization correlations were 0.088 and 0.056, respectively. The differences support peer-specific investigation of demand and service mix.

![Exact-window rank associations between each ED measure and patient-service margin or occupancy](figures/findings/quality_associations.png)

## Hypothetical margin sensitivity

The latest cohort has a maximum compatible history of two years and zero hospitals with five compatible annual periods. Five periods would allow a three-year initial fit, two temporal holdouts and comparison with a last-observation baseline. The release supports static sensitivity analysis.

| Scenario status | Net patient revenue assumption | Operating expense assumption | Resulting patient-service margin |
| --- | ---: | ---: | ---: |
| Observed FY2024 basis | 0% | 0% | −2.49% |
| Hypothetical expense pressure | 0% | +3% | −5.57% |
| Hypothetical partial revenue offset | +2% | +3% | −3.50% |
| Hypothetical combined stress | −2% | +6% | −10.86% |

The stress test scales the paired revenue and expense totals for the same 5,563 hospitals, with volume and cohort composition fixed. The revenue increase required for break-even under the +3% expense assumption is **5.57%** on that basis. These are arithmetic planning outcomes without probabilities or temporal forecast estimates.

![Sixteen static expense and revenue combinations with the observed FY2024 basis outlined](figures/findings/scenario_sensitivity.png)

## Recommendations for hospital leadership

1. **Track both the weighted margin and the peer median.** Use the former for the aggregate financial exposure and the latter for the typical hospital. Review outlying filings and small denominators before setting cost-intensity targets.
2. **Compare financial trends on a matched population.** For each planning review, pair contiguous filings, surface missing coverage and inspect the change against comparable type and bed cohorts. Validate signals alongside local case mix and service-line costs.
3. **Investigate ED throughput with internal operational data.** Prioritize the high-occupancy matched peers, then examine ED demand, acuity, staffing and boarding data before choosing interventions. The archive contains facility-level associations only.
4. **Keep leadership scenarios tied to local assumptions.** Use the revenue and expense grid to identify break-even thresholds and replace the uniform shocks with organization-specific assumptions when building a budget.

The archive covers reporting facilities in selected releases. Fiscal end-year cohorts contain different fiscal close dates, roster attributes are from a later as-of snapshot, and quality availability varies across facilities. Inflation, service-line allocation, hospital-system clustering, case mix and policy context remain outside the models. [Statistical methodology and limitations](STATISTICAL_METHODS.md)
