# Hospital financial pressure, capacity and ED performance

## Executive summary

Hospital leaders need to know where patient-service operations are under pressure, whether comparable hospitals are improving, and where utilization signals warrant an operational review. Public cost reports and quality releases can support those questions if the comparisons use compatible periods and show who contributed to each measure.

The verified FY2024 cohort had **5,788 qualifying annual filings**. Among 5,563 hospitals with eligible revenue and expense inputs, the aggregate patient-service deficit was **$35.98 billion** and the revenue-weighted margin was **−2.49%**. A separate comparison of 3,088 hospitals with contiguous filings and two eligible margins found a median improvement of **1.43 percentage points**. Leadership can use these two views to distinguish the latest aggregate exposure from improvement within the same hospitals. [Detailed findings](FINANCIAL_AND_OPERATIONAL_FINDINGS.md) · [Executive Overview in Tableau](https://public.tableau.com/views/HealthcareOperationsandFinancialIntelligence-DesktopRepair/ExecutiveOverview?:showVizHome=no)

## Questions the platform answers

| Leadership question | Evidence available |
| --- | --- |
| How much net patient revenue, operating expense and patient-service margin did facilities report? | Financial totals with their own reporting counts, paired margin components and comparable state or hospital-type benchmarks. |
| Are the same hospitals improving? | One contiguous FY2023-to-FY2024 transition per eligible hospital, with separate counts and intervals for revenue, expense, margin and occupancy. |
| Which capacity or ED patterns deserve follow-up? | Bed tiers, weighted occupancy, all-service cost intensity and facility-level quality relationships for exact reporting windows. |
| What margin would a specified revenue or expense shock imply? | An arithmetic sensitivity grid on a fixed FY2024 cohort and the revenue growth needed for break-even under a selected expense assumption. |

## Data and method

The study uses 2023 and 2024 **CMS Hospital Provider Cost Report** files for reported finance and utilization. **Hospital General Information** supplies facility characteristics. **Timely and Effective Care – Hospital** supplies ED measures. The roster and quality extracts come from the August 14, 2025 Care Compare archive. The reporting snapshot includes 9,656 accepted fiscal facts and 9,246 curated quality observations. Annual results use 9,098 selected filings with one accepted 350–380 day interval per hospital and actual fiscal end year. CMS Certification Numbers (CCNs) remain six-character text, and quality observations retain their published measurement dates and score status. [CMS source inventory](DATA_SOURCES.md) · [Analysis methods](STATISTICAL_METHODS.md)

Peer comparisons use CMS hospital type and fixed bed tiers. The year-over-year analysis pairs each hospital with its own immediately preceding fiscal interval. Quality comparisons require the same CCN and both date boundaries. Published scores with unavailable or suppressed values contribute to coverage counts and remain missing in numeric analysis. [Warehouse grains](ARCHITECTURE.md) · [KPI dictionary](KPI_DICTIONARY.md)

## Financial results

| Observed measure | FY ending 2023 | FY ending 2024 |
| --- | ---: | ---: |
| Qualifying annual filings | 3,310 | 5,788 |
| Reported net patient revenue | $769.25B (3,223) | $1,439.59B (5,570) |
| Reported operating expenses | $801.41B (3,271) | $1,499.95B (5,714) |
| Reported net income | $54.32B (3,267) | $107.13B (5,709) |
| Weighted patient-service margin | −2.92% (3,221) | −2.49% (5,563) |
| Median hospital patient-service margin | −2.12% (3,221) | −1.56% (5,563) |

The numbers in parentheses are metric-specific counts. Patient-service margin divides the sum of eligible patient-service income by the sum of revenue from those same rows. The FY2024 pair used $1,443.03B of eligible revenue and $1,479.00B of operating expenses. The separate reported net income total uses a broader financial statement line. In FY2024, 3,017 of the 5,563 margin-eligible hospitals reported negative patient-service margins. [Financial controls and cohort definitions](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#observed-financial-and-utilization-performance)

The annual populations changed substantially. Across the 3,088 valid margin pairs, the median gain was **1.43 percentage points** with a **95% bootstrap interval of 1.20–1.66**. Median net patient revenue increased 8.06% across 3,088 valid revenue pairs. Median operating expense increased 6.27% across 3,140 valid expense pairs. Each result describes its own hospital cohort, and the annual totals reflect changes in coverage as well as any change in operations. [Paired results and intervals](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#observed-same-hospital-change)

Even within a narrow peer comparison, context matters. Among 1–49-bed hospitals with exact calendar-2024 filings, median patient-service margin was **+1.86%** in acute care (n=289) and **−5.39%** in critical access (n=491). The estimated median gap was **7.26 points** (95% interval 4.93–10.22). This supports a review of service mix and reimbursement context within the relevant peer group. [Peer comparisons](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#peers-geography-and-financial-performance)

## Utilization and cost intensity

FY2024 weighted occupancy was **67.00%** across 5,659 eligible hospitals. Median facility occupancy was **33.2%** in the 1–49 bed tier and **75.0%** in the 300+ bed tier. FY2024 weighted all-service cost intensity was **$6,206 per inpatient day** and **$35,528 per inpatient discharge**, each from its own paired numerator and denominator. Those cost rates divide total reported hospital costs across all services by inpatient volume. They support screening for unusual intensity. An inpatient-only rate would require an allocated inpatient cost numerator. [Utilization and financial results](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#observed-financial-and-utilization-performance)

The expense model describes how operating expense varied with inpatient days, period-end beds and facility characteristics within calendar 2024. It used 2,050 complete cases. Days and beds shared substantial information about scale, and their separate coefficients changed under an expense-tail sensitivity check. Use those results to select filings and operating models for review. [Expense model and sensitivity](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#expense-drivers-and-unusual-filings)

## Quality coverage and the ED signal

| Measure and exact period | Annual filings with those dates | Exact numeric scores | Occupancy association |
| --- | ---: | ---: | --- |
| OP-18b ED visit duration · Oct 1, 2023–Sep 30, 2024 | 864 | 677 | ρ = 0.645, 95% interval 0.597–0.688, 670 complete pairs |
| OP-22 left without being seen · Jan 1–Dec 31, 2023 | 2,362 | 1,477 | ρ = 0.328, 95% interval 0.280–0.374, 1,469 complete pairs |

OP-18b is a facility median in minutes. OP-22 is a facility percentage. The associations compare ranks across hospitals in their corresponding windows. The OP-18b occupancy association remained positive among acute care hospitals (ρ = 0.612, n=467). The data describe a facility-level pattern. Demand, acuity, staffing, boarding, service mix and reporting selection may all matter for a local explanation. [Quality coverage and association results](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#observed-quality-relationships-and-reporting-coverage)

## Financial sensitivity

The scenario grid applies uniform revenue and expense assumptions to the observed FY2024 components from 5,563 eligible hospitals. Hospital mix and volume stay fixed. The historical release has two compatible fiscal years. The grid provides planning sensitivities with no assigned probabilities or forecast horizon. [Scenario methodology](STATISTICAL_METHODS.md#forecast-decision-and-scenarios)

| Classification | Net patient revenue change | Operating expense change | Patient-service margin |
| --- | ---: | ---: | ---: |
| Observed FY2024 basis | 0% | 0% | −2.49% |
| Hypothetical expense pressure | 0% | +3% | −5.57% |
| Hypothetical partial revenue offset | +2% | +3% | −3.50% |
| Hypothetical combined stress | −2% | +6% | −10.86% |

Under the +3% expense assumption, net patient revenue would have to rise **5.57%** from the observed basis to break even. This threshold supports a planning discussion about the feasibility of revenue and expense assumptions. [Verified scenario grid](FINANCIAL_AND_OPERATIONAL_FINDINGS.md#hypothetical-margin-sensitivity)

## Implications for leadership

1. **Review financial exposure and typical performance together.** Pair the weighted patient-service margin with the peer median and eligible count. Inspect the reported revenue and expense components for facilities with extreme ratios or very small denominators.
2. **Use contiguous filings for trend claims.** Compare an organization with its own prior period and comparable peer groups. Keep the FY2024 national release cross-section for context.
3. **Investigate ED throughput where the signal is operationally relevant.** Compare local occupancy with arrival volume, acuity, staffing and boarding during the same period before choosing an intervention. The public data can identify a question for the operations team.
4. **Use the sensitivity grid to test a budget assumption.** Ask whether the required revenue growth is plausible for the organization's payer mix and reimbursement context. Replace uniform shocks with local assumptions when preparing an actual budget.

## Limits on interpretation

CMS revisions can change a fresh acquisition. Public cost reports omit authoritative filing revision status, fiscal close dates differ, and hospital attributes describe an archived roster. Financial totals and ratios use eligible reporting cohorts. Missing quality scores may be associated with facility characteristics. The intervals describe uncertainty under the stated resampling assumptions, including facility independence, and the analysis does not adjust for hospital-system clustering, case mix, service-line costs, inflation or local payer policy. The statistical results support benchmarking and review. Causal or patient-level conclusions require additional evidence. [Full methodology and limitations](STATISTICAL_METHODS.md)
