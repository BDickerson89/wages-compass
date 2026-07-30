"""
Download and store BLS JOLTS (Job Openings and Labor Turnover Survey) data.

Stores annualised total-separation rates by NAICS industry group in SQLite.

Usage:
    python -m wages_compass.pipeline.fetch_jolts

Outputs:
    wages_compass/data_processed/bls_benchmark.db  (table: jolts_separation)
    wages_compass/data_raw/bls/jolts/              (cached flat files — gitignored)
"""

from __future__ import annotations

import argparse
import io
import sqlite3
from pathlib import Path

import urllib.request

import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR   = REPO_ROOT / "wages_compass" / "data_raw" / "bls" / "jolts"
DB_PATH   = REPO_ROOT / "wages_compass" / "data_processed" / "bls_benchmark.db"

BASE_URL  = "https://download.bls.gov/pub/time.series/jt/"

# Files we need from the BLS flat-file directory
FILES = {
    "series":      "jt.series",
    "industry":    "jt.industry",
    "dataelement": "jt.dataelement",
    "ratelevel":   "jt.ratelevel",
    "seasonal":    "jt.seasonal",
    "data":        "jt.data.1.AllItems",
}

# We want total separations (TSR) not counts (TSL)
DATA_ELEMENT_TSR = "TS"   # total separations rate
RATE_LEVEL_R     = "R"    # rate (percent), not level
SEASONAL_U       = "U"    # unadjusted (seasonally-adjusted is "S")

# Map BLS NAICS industry_code → friendly label used by the Wage Tool
INDUSTRY_LABELS: dict[str, str] = {
    "000000": "All industries",
    "230000": "Construction",
    "320000": "Manufacturing",
    "420000": "Wholesale Trade",
    "440000": "Retail Trade",
    "480000": "Transportation & Warehousing",
    "510000": "Information",
    "520000": "Finance & Insurance",
    "540000": "Professional & Business Services",
    "620000": "Healthcare & Social Assistance",
    "710000": "Arts, Entertainment & Recreation",
    "720000": "Accommodation & Food Services",
    "810000": "Other Services",
    "900000": "Government",
}


def _download(filename: str) -> bytes:
    """Download a JOLTS flat file, caching locally.

    BLS download.bls.gov requires a 'research/1.0 <email>' User-Agent;
    generic browser strings are blocked by Akamai CDN.
    """
    dest = RAW_DIR / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        print(f"  cached: {filename}")
        return dest.read_bytes()
    url = BASE_URL + filename
    print(f"  downloading {filename} …", end=" ", flush=True)
    req = urllib.request.Request(
        url, headers={"User-Agent": "research/1.0 dickerbm@gmail.com"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    dest.write_bytes(data)
    print(f"done ({len(data) // 1024:,} KB)")
    return data


def _read_tsv(content: bytes) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(content), sep="\t", dtype=str).rename(
        columns=lambda c: c.strip()
    )


def fetch_jolts(start_year: int = 2015) -> None:
    print("\n=== JOLTS separation rates ===")

    # 1. Download lookup tables
    series_df      = _read_tsv(_download(FILES["series"]))
    industry_df    = _read_tsv(_download(FILES["industry"]))
    dataelement_df = _read_tsv(_download(FILES["dataelement"]))

    # 2. Filter series to: total separations rate, unadjusted
    # series_id format: JT[seasonal][supersector][industry_code][size][dataelement][ratelevel]
    # We filter on the structured columns BLS provides in jt.series
    series_df.columns = [c.strip() for c in series_df.columns]

    # Strip all string values so joins work reliably (BLS flat files have trailing spaces)
    for col in series_df.select_dtypes("object").columns:
        series_df[col] = series_df[col].str.strip()

    wanted = series_df[
        (series_df["dataelement_code"] == DATA_ELEMENT_TSR) &
        (series_df["ratelevel_code"]   == RATE_LEVEL_R) &
        (series_df["seasonal"]         == SEASONAL_U) &
        (series_df["state_code"]       == "00") &   # national only
        (series_df["area_code"]        == "00000")  # national only
    ].copy()

    if wanted.empty:
        wanted = series_df[series_df["series_id"].str.contains("TSR", na=False)].copy()

    print(f"  {len(wanted)} TSR series found")

    # Keep only industries we care about
    wanted = wanted[wanted["industry_code"].isin(INDUSTRY_LABELS)]
    print(f"  {len(wanted)} after industry filter")

    if wanted.empty:
        print("  WARNING: no matching series — check BLS column names")
        print("  series columns:", series_df.columns.tolist())
        return

    # 3. Download and filter the data file
    data_raw = _read_tsv(_download(FILES["data"]))
    data_raw["series_id"] = data_raw["series_id"].str.strip()
    data_raw["year"]      = data_raw["year"].str.strip().astype(int, errors="ignore")
    data_raw["value"]     = pd.to_numeric(data_raw["value"].str.strip(), errors="coerce")

    target_ids = set(wanted["series_id"].str.strip())
    data_df = data_raw[data_raw["series_id"].isin(target_ids)].copy()
    data_df = data_df[data_df["year"] >= start_year]
    print(f"  {len(data_df):,} data rows (year ≥ {start_year})")

    # 4. Annualise: average monthly rates → annual rate per series per year
    annual = (
        data_df.groupby(["series_id", "year"])["value"]
        .mean()
        .reset_index()
        .rename(columns={"value": "avg_monthly_rate"})
    )
    # Annualised rate ≈ monthly × 12, but BLS reports monthly separation rate directly.
    # We store the monthly rate; callers multiply by 12 for annual if needed.
    annual["annual_rate"] = annual["avg_monthly_rate"] * 12

    # 5. Join industry label (series_id already stripped above; data file stripped at step 3)
    id_to_industry = wanted.set_index("series_id")["industry_code"].to_dict()
    annual["industry_code"]  = annual["series_id"].map(id_to_industry)
    annual["industry_label"] = annual["industry_code"].map(INDUSTRY_LABELS)

    # 6. Compute a single "benchmark" rate per industry = mean of available years
    benchmark = (
        annual.groupby(["industry_code", "industry_label"])["annual_rate"]
        .mean()
        .reset_index()
        .rename(columns={"annual_rate": "benchmark_annual_separation_rate"})
    )
    print(f"\n  Industry benchmarks (annual separation rate %):")
    for _, row in benchmark.iterrows():
        print(f"    {row['industry_label']:40s}  {row['benchmark_annual_separation_rate']:.1f}%")

    # 7. Write to SQLite
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    annual.to_sql("jolts_monthly", con, if_exists="replace", index=False)
    benchmark.to_sql("jolts_separation", con, if_exists="replace", index=False)
    con.commit()
    con.close()
    print(f"\n  saved → {DB_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch BLS JOLTS separation rates")
    parser.add_argument("--start-year", type=int, default=2015)
    args = parser.parse_args()
    fetch_jolts(start_year=args.start_year)
