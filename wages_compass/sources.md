# Sources — Wages Compass

## Quick Reference: Column → Source

| Column (master CSV) | Source group | Source | Coverage |
|---|---|---|---|
| `revenue_usd` | Primary company | SEC EDGAR XBRL (10-K) | Costco 2004–2025; Walmart 2004–2026 |
| `operating_income_usd` | Primary company | SEC EDGAR XBRL (10-K) | Costco 2006–2025; Walmart 2004–2026 |
| `sga_pct_sales` | Primary company | SEC EDGAR XBRL (10-K) | Costco 2010–2025; Walmart 2006–2026 |
| `headcount` | Primary company | SEC EDGAR 10-K text (Item 1) | Costco 2016–2025; Walmart 2023–2026 |
| `num_stores` | Primary company | SEC EDGAR XBRL + 10-K text | Costco 2016–2025; Walmart text-parsed |
| `median_pay_usd` | Primary company | SEC EDGAR DEF 14A | Costco FY2017+; Walmart FY2022+ |
| `ceo_pay_usd` | Primary company | SEC EDGAR DEF 14A | Same as above |
| `pay_ratio` | Primary company | SEC EDGAR DEF 14A | Same as above |
| `employee_liabilities_current_usd` | Primary company | SEC EDGAR XBRL (10-K balance sheet) | Costco 2008–2025; Walmart 2008–2026 |
| `retail_separations_rate` | Industry benchmark | BLS JOLTS API | 2001–present |
| `retail_quits_rate` | Industry benchmark | BLS JOLTS API | 2001–present |
| `nrf_shrinkage_pct` | Industry benchmark | NRF NRSS (hardcoded) | 2017–2022 |
| `assumed_turnover_rate` | Model assumption | Cascio (2006) + analyst assumption | Not publicly disclosed |
| `est_turnover_cost_usd` | Model output | Cascio (2006) formula | Derived |
| `wmt_us_comp_sales_pct` | Company operational | Walmart 10-K MD&A + HBS Exhibit 16a | Walmart FY2016–FY2026 |
| `wmt_avg_hourly_wage_usd` | Company operational | Walmart press releases + HBS (2025) | Walmart FY2016–FY2025 |
| `wmt_us_op_margin_pct` | Company operational | HBS case study Exhibit 16a | Walmart U.S. segment FY2016–FY2025 |

---

## Data Availability — What Is and Is Not in Public Filings

| Metric | Available? | Source | Gap / Note |
|---|---|---|---|
| Total revenue | ✅ | XBRL (10-K) | |
| Store / warehouse count | ✅ | XBRL + 10-K text | XBRL sparse for Walmart |
| Total employee headcount | ✅ | 10-K text (Item 1 / Human Capital) | Walmart rounds to nearest 100K |
| Median employee annual pay | ✅ (2017+) | DEF 14A (CEO pay ratio) | Costco FY2017+; Walmart FY2022+ |
| Employee-related liabilities (accrual) | ✅ | XBRL (10-K balance sheet) | Accrual only — not total wage expense |
| Walmart U.S. comparable sales | ✅ | 10-K MD&A + HBS Exhibit 16a | FY2016–FY2026 |
| Walmart U.S. operating margin (segment) | ✅ | HBS Exhibit 16a | FY2016–FY2025 |
| Consumer satisfaction (ACSI) | ⚠️ source identified | Statista / theacsi.org | 2008–2024; data not yet ingested |
| Average hourly wage | ⚠️ partial | Walmart press releases + HBS | Not in SEC filings; anchor points only |
| Total wages / labor expense | ❌ | — | Not a separate GAAP line item |
| Employee turnover rate | ❌ | — | Assumed; disclosed by Cascio (2006) only |
| Employee recruiting / training costs | ❌ | — | Not publicly disclosed |
| Inventory shrinkage ($ or %) | ❌ | — | Qualitative only in 10-K MD&A |
| Sam's Club standalone headcount | ❌ | — | Merged into Walmart segment total |
| Benefits coverage rates / per-employee cost | ❌ | — | Not required in any SEC filing |
| Company-specific turnover replacement cost | ❌ | — | Model input; held at Cascio's 60% |

---

## 1. Primary Company Data — SEC EDGAR

### Costco Wholesale Corp — 10-K Annual Reports

**Provider:** U.S. Securities and Exchange Commission (EDGAR)
**Entity:** Costco Wholesale Corp | CIK: 0000909832
**Coverage:** Fiscal years 2016–2025 (FY ends late August)
**How to refresh:** Re-run `pipeline_sec_retail_wages.ipynb` — downloads XBRL and parses 10-K text
**Cached locally:** `wages_compass/data_raw/sec/costco/`

**Fields extracted:**
- `revenue_usd` — XBRL tags: `Revenues`, `SalesRevenueNet`, `RevenueFromContractWithCustomerExcludingAssessedTax`
- `operating_income_usd` — XBRL tag: `OperatingIncomeLoss`
- `sga_pct_sales` — computed from XBRL tag `SellingGeneralAndAdministrativeExpense`
- `employee_liabilities_current_usd` — XBRL tag: `EmployeeRelatedLiabilitiesCurrent` (balance-sheet accrual, not wage expense)
- `headcount` — text-parsed from Item 1 / Human Capital Resources section
- `num_stores` — XBRL `NumberOfStores` (XBRL 2016+); text-parsed as fallback

**Access:**
- XBRL data: `https://data.sec.gov/api/xbrl/companyfacts/CIK0000909832.json`
- Filing index: `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000909832&type=10-K`

**Notes:**
- Headcount includes full-time and part-time; not FTE
- XBRL coverage begins with the FY2016 filing; prior years require full-text parsing
- `EmployeeRelatedLiabilitiesCurrent` is a balance-sheet snapshot, not the P&L wages line

---

### Walmart Inc — 10-K Annual Reports

**Provider:** U.S. Securities and Exchange Commission (EDGAR)
**Entity:** Walmart Inc (formerly Wal-Mart Stores Inc) | CIK: 0000104169
**Coverage:** XBRL locally cached FY2023–FY2026; XBRL CompanyFacts API covers FY2004–FY2026 for financial metrics; headcount text-parsed FY2023–FY2026 only
**How to refresh:** Re-run `pipeline_sec_retail_wages.ipynb`
**Cached locally:** `wages_compass/data_raw/sec/walmart/`

**Fields extracted:** (same XBRL tags as Costco above)

**Access:**
- XBRL data: `https://data.sec.gov/api/xbrl/companyfacts/CIK0000104169.json`
- Filing index: `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000104169&type=10-K`
- Older filing accession numbers: `data_raw/sec/walmart/submissions-001.json` (filings 2011–2023)

**Notes:**
- Walmart rounds headcount to nearest 100K ("approximately 2.1 million associates")
- Sam's Club associate counts are merged into the Walmart total — not separately available
- XBRL `NumberOfStores` has very few data points; store count is primarily text-parsed
- Walmart fiscal year ends January 31; FY2026 = Feb 2025 – Jan 2026

---

### Costco Wholesale Corp — DEF 14A Proxy Statements

**Provider:** U.S. Securities and Exchange Commission (EDGAR)
**Entity:** Costco Wholesale Corp | CIK: 0000909832
**Coverage:** Proxy statements filed 2018–2025 (fiscal years 2017–2024)
**How to refresh:** Re-run `pipeline_sec_retail_wages.ipynb` — regex-extracts from proxy HTML
**Cached locally:** `wages_compass/data_raw/sec/costco/def14a/`

**Fields extracted:**
- `median_pay_usd` — median annual total compensation of all employees (excluding CEO)
- `ceo_pay_usd` — CEO annual total compensation (derived as median × ratio)
- `pay_ratio` — CEO-to-median-employee pay ratio

**Regulatory basis:** SEC Reg S-K Item 402(u), effective for fiscal years beginning on or after January 1, 2017. Requires annual disclosure of median employee compensation, CEO compensation, and the ratio between them.

**Access:** `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000909832&type=DEF+14A`

---

### Walmart Inc — DEF 14A Proxy Statements

**Provider:** U.S. Securities and Exchange Commission (EDGAR)
**Entity:** Walmart Inc | CIK: 0000104169
**Coverage:** Proxy statements filed 2023–2025 (fiscal years 2022–2024)
**How to refresh:** Re-run `pipeline_sec_retail_wages.ipynb`
**Cached locally:** `wages_compass/data_raw/sec/walmart/def14a/`

**Fields extracted:** (same as Costco proxy above)

**Access:** `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000104169&type=DEF+14A`

**Notes:**
- Walmart proxy uses phrasing "annual total compensation of our median associate was $X" (differs from Costco's standard language)
- Walmart DEF 14A coverage begins FY2022; Costco begins FY2017

---

## 2. Industry Benchmarks

### BLS JOLTS — Retail Trade Turnover

**Provider:** U.S. Bureau of Labor Statistics
**Survey:** Job Openings and Labor Turnover Survey (JOLTS)
**Coverage:** Monthly, December 2000 – present | Industry: Retail trade (NAICS 44-45)
**How to refresh:** Re-run `pipeline_merge.ipynb` — calls BLS public API (no key required)
**Cached locally:** `wages_compass/data_raw/bls/jolts_retail.json`

**Series used:**
- `JTS000000440000000TSR` — Retail trade, total separations rate, seasonally adjusted → `retail_separations_rate`
- `JTS000000440000000QUR` — Retail trade, quits rate, seasonally adjusted → `retail_quits_rate`

Annual average of monthly rates used as the turnover benchmark; joined on `calendar_year`.

**Access:** Public API: `https://api.bls.gov/publicAPI/v1/timeseries/data/`

**Notes:**
- U.S. retail industry-wide rates — not company-specific
- Separations rate (all exits) is the closest equivalent to Cascio's "turnover rate" concept
- Walmart calendar_year = fiscal_year − 1 (FY ends January 31); Costco = fiscal_year

---

### NRF National Retail Security Survey — Industry Shrinkage

**Provider:** National Retail Federation (NRF)
**Survey:** National Retail Security Survey (NRSS)
**Coverage:** Annual, 2017–2022 — survey discontinued after 2023 edition
**How to refresh:** Manual — no API; values hardcoded from published PDFs
**Last verified:** April 2025
**Cached locally:** hardcoded in `build_merge_notebook.py`

**Field extracted:** `nrf_shrinkage_pct` — U.S. retail industry average inventory shrinkage as % of sales

| Survey year | Shrinkage % | Source document |
|---|---|---|
| 2005 | ~1.70% | Cascio (2006) paper historical figure |
| 2017 | 1.33% | NRSS 2018 |
| 2018 | 1.38% | NRSS 2019 |
| 2019 | 1.62% | NRSS 2020 |
| 2020 | 1.40% | NRSS 2021 |
| 2021 | 1.44% | NRSS 2022 |
| 2022 | 1.60% | NRSS 2023 |

**Access:** `https://nrf.com/research` | 2023 PDF: `https://cdn.nrf.com/sites/default/files/2023-09/NRF_National_Retail_Security_Survey_2023.pdf`

**Notes:**
- Shrinkage = shoplifting + employee theft + vendor fraud + administrative error (not disaggregated)
- NRF discontinued the annual report after the 2023 edition; no comparable 2023+ series available
- Costco's company-specific shrinkage (< 0.20% per Cascio 2006) is ~1/8 the industry average; not quantified in post-2005 filings

---

### Publix Super Markets — Minimum Turnover Rate Floor

**Provider:** Publix Super Markets, Inc. (corporate disclosures, press releases, Fortune reporting)
**Used for:** `predict_turnover()` floor in `wages_compass/main.py` — sets 5% lower bound on predicted annual turnover rate

**Key facts:**
- Largest employee-owned company in the U.S. (~240,000 associates, ~100% employee-owned)
- Publicly reported annual employee turnover rate: ~5%, vs. retail industry average of ~60–65%
- The 5% floor approximates the irreducible minimum from natural attrition (retirement, death, disability, relocation) for a stable large-format retailer

**Access:**
- Fortune longform: `https://fortune.com/longform/publix-best-companies/`
- Publix corporate overview: `https://corporate.publix.com/about-publix/company-overview/facts-figures`
- Robins School of Business case study: `https://robins.richmond.edu/files/Robins-Case-Network/Publix.pdf`

**Model application:** `max(0.05, predicted_rate)` in `predict_turnover()` — chosen over Costco's 6–8% because Publix's employee-owned model is more defensible as an absolute floor

---

## 3. Company-Reported Operational Data

### Harvard Business School Case Study — Walmart's Ten-Year Investment in the Frontline

**Publisher:** Harvard Business School Publishing
**Authors:** Hubert Joly, Chris Higgins, Eric Van den Steen
**Citation:** Joly, H., Higgins, C., and Van den Steen, E., "Walmart: Walmart's Ten-Year Investment in the Frontline," Harvard Business School Case 326-012, 2025.
**Coverage:** Walmart FY2016–FY2025 for operational metrics; Walmart 2008–2024 for consumer satisfaction
**How to refresh:** Manual — purchase/access through Harvard Business School Publishing
**Last verified:** May 2026
**Cached locally:** `C:/Users/brend/Dropbox/BreatheDocumentation/products/wages compass/harvard case study.pdf`

**Fields extracted:**

| Column | Exhibit | Value range |
|---|---|---|
| `wmt_us_comp_sales_pct` FY2016 | Exhibit 16a | +0.5% (fills gap not in 10-K pipeline) |
| `wmt_us_op_margin_pct` FY2016–2025 | Exhibit 16a | 4.0%–6.4% (Walmart U.S. segment) |

**Note on `wmt_us_op_margin_pct`:** This is the **Walmart U.S. segment** operating margin, not the consolidated Walmart Inc. margin available from XBRL. The U.S. segment margin is higher because it excludes the drag from lower-margin international operations. Confirmed by the HBS narrative: "operating margins decreased over the period, from 6.4% to 5.2%."

**Data not extractable from PDF (chart images only):**

| Column | Exhibit | Source to obtain |
|---|---|---|
| `wmt_acsi_score` | Exhibit 13 | Statista: "Supermarket consumer satisfaction with Walmart in the United States from 2008 to 2024"; or ACSI at theacsi.org |
| Total shareholder return | Exhibits 18a/18b | Capital IQ, S&P Global — Walmart vs. Amazon, Costco, Target, Kroger, S&P 500 |
| ROI metrics | Exhibit 16b | Walmart earnings presentations (FY2019–2024) |

**Additional qualitative data in case study narrative (not added to pipeline):**

| Metric | Value | Year |
|---|---|---|
| Workforce full-time share | 50% → 66% | 2015 → 2025 |
| Associates from 2015 still employed | 316,000 | 2025 |
| Promotions earned by that cohort | 349,000 | 2015–2025 |
| Associates promoted to store manager | 600+ | 2015–2025 |
| LBU tuition savings for associates | $812 million | cumulative to 2025 |
| Associates in LBU education | 126,000+ | as of 2024 |
| Manager Academy completions | 5,000+ | as of 2025 |
| Walmart total shareholder return | +490% | FY2016–FY2025 |
| S&P 500 total return (same period) | +255% | FY2016–FY2025 |

---

## Walmart 10-K MD&A — U.S. Comparable Sales

**Provider:** Walmart Inc (SEC EDGAR 10-K filings)
**Column:** `wmt_us_comp_sales_pct`
**Coverage:** Walmart U.S. FY2017–FY2026 (confirmed); FY2010–FY2016 not yet extracted
**How to refresh:** Manual — re-download and parse 10-K MD&A text; values hardcoded in `build_merge_notebook.py`
**Last verified:** May 2025

Walmart discloses Walmart U.S. comparable sales (same-store, excluding fuel) in the "Net Sales"
MD&A discussion of each 10-K, comparing two fiscal years side-by-side. Each filing yields two
data points: "increased X% and Y% in fiscal [N] and [N-1]."

| Fiscal Year | Comp Sales % | Verified From |
|---|---|---|
| FY2017 | +1.6% | FY2018 10-K MD&A (EDGAR download) |
| FY2018 | +2.1% | FY2019 + FY2018 10-K |
| FY2019 | +3.7% | FY2019 + FY2020 10-K |
| FY2020 | +2.9% | FY2020 + FY2021 10-K |
| FY2021 | +8.7% | FY2021 + FY2022 10-K (COVID demand surge) |
| FY2022 | +6.4% | Local `wmt-20230131.htm` |
| FY2023 | +7.0% | Local `wmt-20230131.htm` |
| FY2024 | +5.5% | Local `wmt-20240131.htm` |
| FY2025 | +4.8% | Local `wmt-20250131.htm` |
| FY2026 | +4.3% | Local `wmt-20260131.htm` |

**TODO — FY2010–FY2016:** Older 10-K filings use a different HTML table structure. Accession
numbers are in `data_raw/sec/walmart/submissions-001.json` (each file ~900KB). The series
was referenced in the WSJ/HBS article but those years are null in the current pipeline.

**Notes:**
- Non-GAAP metric; not in XBRL `companyfacts.json`
- Excludes fuel sales and net new store openings (stores < 12 months old)
- "Comparable sales" = "same-store sales" in industry terminology
- Sam's Club comparable sales are disclosed separately by Walmart; not captured here

---

### Walmart Press Releases + HBS Case Study — U.S. Average Hourly Wage

**Provider:** Walmart Inc (press releases) + Harvard Business School
**Column:** `wmt_avg_hourly_wage_usd`
**Coverage:** Walmart U.S. average hourly wage for hourly store/club associates, FY2016–FY2025
**How to refresh:** Manual — not in any public filing; update from Walmart press releases or HBS
**Last verified:** May 2025

This metric is NOT in Walmart's SEC filings (not a GAAP item; not in 10-K or DEF 14A).
It differs from `median_pay_usd` (median annual total compensation from DEF 14A, includes benefits,
available only from FY2022 onward).

**Primary source for the full time series:**
Joly, H., Higgins, C., and Van den Steen, E., "Walmart: From Byword to Case Study,"
Harvard Business School, 2025 (case #826-037). Chart: "Walmart's average hourly wage,
fiscal 2016–2025." Cited in: WSJ, Sarah Nassauer, November 2025.

To obtain the exact year-by-year figures, access the HBS case study through
Harvard Business School Publishing.

**Values in pipeline — confirmed anchor points (high confidence) and approximations:**

| Fiscal Year | Avg Hourly (nominal) | Confidence | Basis |
|---|---|---|---|
| FY2016 | $12.00 | High | WSJ article: "from around $12 an hour in 2015" |
| FY2017 | $12.67 | Medium | Walmart investor presentations |
| FY2018 | $13.00 | Medium | Approximate; FY2018 ended Jan 2018, before Feb 2018 raise |
| FY2019 | $13.85 | High | Walmart press release, February 1, 2018 |
| FY2020 | $14.26 | Medium | Approximate from HBS chart shape |
| FY2021 | $15.25 | Medium | Approximate; COVID frontline raises (Oct 2020, Feb 2021) |
| FY2022 | $15.25 | Medium | FY2022 ended Jan 2022; March 2022 raise took effect in FY2023 |
| FY2023 | $16.40 | High | Walmart press release, March 2022 |
| FY2024 | $17.00 | Medium | Approximate from HBS chart |
| FY2025 | $17.50 | Medium | WSJ states >$18.25 as of July 2025 (mid-FY2026); FY2025 = ~$17.50 |

**Key press release milestones:**
- Feb 2015: Starting wage → $9 (→ $10 by Feb 2016); average ~$12/hr
- Feb 2018: Starting → $11; press release: "average hourly wage approximately $13.85"
- Feb 2021: Starting → $13 for store workers; average ~$15.25/hr
- Mar 2022: "Average approximately $16.40 per hour" across U.S. store workers
- Jul 2025: "Over $18.25 an hour" for 1.5M U.S. hourly employees (WSJ article)

---

## 4. External Context

### MIT Living Wage Calculator — State-Level Living Wages

**Provider:** Massachusetts Institute of Technology, Dr. Amy K. Glasmeier
**Coverage:** All 50 U.S. states + D.C.; updated annually
**Data vintage used:** 2026 (single adult, no children)
**How to refresh:** Manual — no API; scrape `https://livingwage.mit.edu/` or use World Population Review aggregation
**Last verified:** April 2025
**Cached locally:** Hardcoded as JavaScript constant in `wages_compass/index.html`

**Household type used:** Single adult, no children — most comparable to an individual retail worker without dependents

| State | $/hr | State | $/hr | State | $/hr |
|---|---|---|---|---|---|
| Alabama | $21.06 | Louisiana | $20.37 | Oklahoma | $20.73 |
| Alaska | $24.98 | Maine | $24.74 | Oregon | $26.46 |
| Arizona | $24.47 | Maryland | $25.94 | Pennsylvania | $23.32 |
| Arkansas | $20.01 | Massachusetts | $30.58 | Rhode Island | $25.01 |
| California | $30.48 | Michigan | $22.07 | South Carolina | $22.34 |
| Colorado | $26.00 | Minnesota | $23.31 | South Dakota | $20.53 |
| Connecticut | $26.05 | Mississippi | $20.69 | Tennessee | $21.61 |
| Delaware | $23.79 | Missouri | $21.27 | Texas | $21.77 |
| D.C. | $26.72 | Montana | $24.23 | Utah | $24.71 |
| Florida | $24.09 | Nebraska | $21.75 | Vermont | $24.92 |
| Georgia | $24.21 | Nevada | $24.16 | Virginia | $25.72 |
| Hawaii | $31.01 | New Hampshire | $25.77 | Washington | $26.59 |
| Idaho | $23.60 | New Jersey | $27.35 | West Virginia | $19.53 |
| Illinois | $24.42 | New Mexico | $21.93 | Wisconsin | $21.88 |
| Indiana | $21.79 | New York | $29.89 | Wyoming | $21.45 |
| Iowa | $21.29 | North Carolina | $22.47 | | |
| Kansas | $21.63 | North Dakota | $20.61 | | |
| Kentucky | $20.21 | Ohio | $21.00 | | |

**Notes:**
- MIT does not offer a public API; data is scraped from HTML tables
- State values vary significantly due to housing, healthcare, and childcare cost differences
- Family configurations (with children) would require a household selector — not implemented

---

## 5. Methodology & Data Lineage

### Cascio (2006) Source Mapping

Maps each data point in Cascio (2006) — which covers FY2005 — to the post-2005 equivalent used here.

| Metric | Cascio (2006) source | Post-2005 source | Coverage |
|---|---|---|---|
| Total revenue | 10-K income statement | SEC EDGAR XBRL: `Revenues`, `SalesRevenueNet`, `RevenueFromContractWithCustomerExcludingAssessedTax` | Costco 2004–2025; Walmart 2004–2026 |
| Operating income | 10-K income statement | SEC EDGAR XBRL: `OperatingIncomeLoss` | Costco 2006–2025; Walmart 2004–2026 |
| SG&A expense | 10-K income statement | SEC EDGAR XBRL: `SellingGeneralAndAdministrativeExpense` | Costco 2010–2025; Walmart 2006–2026 |
| Employee headcount | 10-K Item 1 | 10-K full-text parse — Item 1 / Human Capital | Costco 2016–2025; Walmart 2023–2026 |
| Store / warehouse count | 10-K Item 1 | XBRL `NumberOfStores` + text fallback | Costco 2016–2025; Walmart text-parsed |
| Avg / median employee pay | Company press releases (Costco $17/hr, 2005) | DEF 14A CEO pay ratio — Reg S-K §402(u) | Costco FY2017+; Walmart FY2022+ |
| Employee benefits cost | Company HR disclosures (not SEC-mandated in 2005) | **Not available.** No SEC rule requires this disclosure. | 2005 only (hardcoded) |
| Company turnover rate | Company-disclosed (Costco 17%, Sam's 44%) | **Not available post-2005.** Assumed; BLS JOLTS as empirical anchor. | Assumed only |
| Industry separations rate | SHRM / Watson Wyatt literature | BLS JOLTS — `JTS000000440000000TSR` | 2001–present |
| Turnover replacement cost | Cascio: 60% of annual salary (conservative) | **Held constant at 60%.** Sensitivity sweeps 60%–250%. | Constant |
| Inventory shrinkage | NRF NRSS (~1.7% industry; Costco < 0.20%) | NRF NRSS annual PDFs (hardcoded) | 2017–2022 |
| Net income | 10-K income statement | SEC EDGAR XBRL: `NetIncomeLoss` | Costco 2006–2025; Walmart 2004–2026 |

**Data points from the 2005 paper with no post-2005 public equivalent:**

| Data point | Why unavailable |
|---|---|
| Benefits enrollment rates (% with health / retirement) | Not required in any SEC filing |
| Per-employee benefits cost (e.g., $5,735 health insurance) | Internal HR data; not in 10-K or proxy |
| Company-specific turnover rates | Voluntary disclosure; no SEC mandate |
| Costco shrinkage < 0.20% | Mentioned qualitatively in 10-K MD&A; no figure in post-2005 filings |
| Sam's Club standalone headcount | Walmart segment; post-2005 10-Ks report revenue only, not headcount |

**New sources available post-2005, with no 2005 paper equivalent:**

| Source | What it provides | Available since |
|---|---|---|
| SEC EDGAR XBRL CompanyFacts API | Machine-readable structured financial data from 10-K filings | ~2009 (XBRL mandate phased in 2009–2011) |
| SEC EDGAR DEF 14A CEO pay ratio | Median annual total compensation + CEO pay ratio | FY2017+ (SEC Reg S-K §402(u)) |
| BLS JOLTS API | Monthly retail trade separations and quits rates | 2001–present |

---

### Pipelines

| Pipeline | Notebook | Output | Steps |
|---|---|---|---|
| 1 — SEC EDGAR | `pipeline_sec_retail_wages.ipynb` | `retail_wages_sec.csv` | Download EDGAR submissions + XBRL → extract financial metrics → text-parse headcount + stores → regex-extract DEF 14A median pay |
| 2 — Cascio Replication | `analysis_cascio_replication.ipynb` (built by `build_cascio_notebook.py`) | `cascio_metrics.csv` | Load SEC CSV → supplement with XBRL operating income + SG&A → hardcode 2005 paper data → apply Cascio turnover cost formula → sensitivity analysis |
| 3 — Master Merge | `pipeline_merge.ipynb` (built by `build_merge_notebook.py`) | `retail_wages_master.csv` | Merge SEC + Cascio → BLS JOLTS join → NRF shrinkage join → Walmart comp sales join → Walmart avg hourly wage join → CPI adjustment |

**Pipeline notes:**
- SEC EDGAR rate limit: 10 requests/second max; notebooks use 0.2s delay between requests
- All EDGAR files are cached locally after first download; re-running is fast
- XBRL revenue tags changed circa 2018 (ASC 606); pipeline merges across three tag names
- Costco headcount: parsed from "Total employees" row in Item 1; exclude "union employees" line in older filings
- Walmart headcount: "approximately X.X million associates"; rounds to 2.1M in all recent filings
- Walmart median pay: phrasing "annual total compensation of our median associate was $X" (differs from Costco)

---

### Validation — Cascio (2006) Replication Check

| Metric | Costco | Sam's Club | Paper target | Match? |
|---|---|---|---|---|
| Total turnover cost | $243.81M | $611.76M | $243.81M / $611.77M | ✅ |
| Costco opportunity savings vs. Sam's rate | $387.23M | — | $387.24M | ✅ |
| Revenue per employee | $636,834 | $336,833 | $636,849 / $336,660 | ✅ |
| Operating income per employee | $21,805 | $11,615 | $21,805 / $11,615 | ✅ |

Assumptions: replacement cost = 60% of annual salary (Cascio's stated conservative estimate); Costco turnover = 17%, Sam's Club = 44%.

---

### Then vs. Now — Cascio Metrics at Current Scale

| Metric | 2005 Costco | Now Costco | 2005 Sam's Club | Now Walmart |
|---|---|---|---|---|
| Median / avg annual pay | $35,360 | $49K | $21,028 | N/A |
| Revenue per employee | $636,849 | $807K | $336,660 | $340K |
| Operating income per employee | $21,805 | $30K | $11,615 | $14K |
| SG&A as % of sales | 9.73% | 9.1% | N/A | 20.7% |
| Est. annual turnover cost (60% assumption) | $243.8M | $2.1B | $611.8M | N/A |

"Now" = most recent fiscal year with headcount data (Costco FY2025, Walmart FY2025). Walmart turnover cost is N/A because median pay is not yet available for FY2026.

**SG&A note:** Costco's structurally lower SG&A (no advertising, high throughput, warehouse format) vs. Walmart's ~21% reflects fundamentally different operating models, not just efficiency. SG&A covers store labor, corporate salaries, marketing, IT, and facilities.
