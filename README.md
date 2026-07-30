# Wages Compass

A full-stack compensation intelligence platform built to give HR and compensation teams real-time insight into local labor markets — filling the 12–18 month data lag that makes traditional benchmark providers like Mercer or Willis Towers Watson too slow to act on.

## What it does

### Compensation Cost Engine
Models the full cost of employee turnover across five components using the Cascio (2006) methodology: separation, vacancy, recruiting, training, and productivity ramp. Each component is exposed as an auditable parameter so Finance can challenge individual line items. Outputs per-event cost, total annual cost, and component breakdown charts.

### Regression-Based Turnover Modeling
Fits linear regression models on BLS OEWS and JOLTS data to predict turnover rates by pay level and industry. Back-solves the regression to recommend the compensation increase needed to hit a target turnover rate, then models the full ROI of getting there — including productivity recovery — under two rollout strategies (new-hire rate vs. full-workforce increase).

### BLS Data Pipeline
- **OEWS** (Occupational Employment and Wage Statistics): ~830 occupations × all NAICS industries × 400+ MSAs. Provides wage percentiles (P25 / median / P75) by occupation, industry, and geography.
- **JOLTS** (Job Openings and Labor Turnover Survey): monthly separation rates by NAICS industry, 2001–present. Used to scale the retail regression to industry-specific turnover norms.
- Both pipelines store to SQLite and are re-runnable at any time.

### Market Intelligence Survey Platform
The survey module addresses the core problem: by the time a comp specialist gets benchmark data, the market has moved. The platform lets specialists:
- Create campaigns targeting plant managers or recruiters
- Import respondent lists via CSV
- Send uniquely tokenized survey links per respondent (no login required to respond)
- Auto-remind non-respondents on a configurable schedule (APScheduler)
- View aggregated results: hard-to-fill roles ranked, named competitors, salary ask vs. posted range gap, benefits candidates request

The results dashboard cross-references survey signals with census compa-ratio analysis to surface plain-language insights: *"San Diego Cashiers sit at 0.985 compa ratio. 2 managers report Cashier as their hardest role to fill (avg 43 days open), and candidates are being lost to Target."*

### Experiment Tracker
Lets specialists record a compensation intervention (baseline rate, target rate, projected savings) and track actual separations over time to measure whether the change moved the needle.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, Uvicorn |
| Data processing | Polars, NumPy |
| Statistical modeling | OLS regression (NumPy polyfit), Cascio cost model |
| Visualization | Plotly — server-side figure JSON, client-side render |
| Database | SQLite — BLS benchmarks, experiments, survey responses |
| Frontend | Vanilla JS / HTML / CSS — no build step required |
| Data sources | BLS OEWS, BLS JOLTS, SEC filings, public retail financials |

## Running locally

```bash
pip install -r wages_compass/requirements.txt
uvicorn wages_compass.main:app --reload --port 8000
```

Open `http://localhost:8000` for the main compensation tool.

### Survey demo (with seeded data)

```bash
python -m wages_compass.seed_demo
uvicorn wages_compass.main:app --reload --port 8000
```

Then open:
- `http://localhost:8000/demo` — specialist dashboard (census analysis + survey results)
- `http://localhost:8000/s/mgr-token-11` — live manager survey form

### BLS data pipeline

```bash
python -m wages_compass.pipeline.fetch_oews
python -m wages_compass.pipeline.fetch_jolts
```

Data is stored in `wages_compass/data_processed/bls_benchmark.db`.

## Key files

| File | Purpose |
|---|---|
| `wages_compass/main.py` | FastAPI app, regression models, cost calculations, all API routes |
| `wages_compass/model_utils.py` | Statistical utilities and model helpers |
| `wages_compass/survey_routes.py` | Survey campaign management, respondent form, results aggregation |
| `wages_compass/survey_db.py` | Survey database schema and connection helpers |
| `wages_compass/survey_dashboard.html` | Specialist dashboard: compa-ratio analysis + survey intelligence |
| `wages_compass/survey_form.html` | Mobile-optimized respondent survey form with conditional logic |
| `wages_compass/seed_demo.py` | Seeds realistic demo data from uploaded census files |
| `wages_compass/pipeline/fetch_oews.py` | BLS OEWS data pipeline — downloads, parses, stores to SQLite |
| `wages_compass/pipeline/fetch_jolts.py` | BLS JOLTS turnover pipeline |
| `wages_compass/index.html` | Main compensation tool frontend |

## Data sources

See `wages_compass/sources.md` for full citations. Core sources:
- [BLS Occupational Employment and Wage Statistics](https://www.bls.gov/oes/)
- [BLS Job Openings and Labor Turnover Survey](https://www.bls.gov/jlt/)
- SEC 10-K filings (Costco, Walmart) for regression training data
- Cascio, W.F. (2006). *Managing Human Resources*. McGraw-Hill.
