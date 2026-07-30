"""
Download and store BLS OEWS (Occupational Employment and Wage Statistics) data.

Usage:
    python -m wages_compass.pipeline.fetch_oews                      # national, 2023
    python -m wages_compass.pipeline.fetch_oews --year 2023 --scope msa

Outputs:
    wages_compass/data_processed/bls_benchmark.db  (table: oews)
    wages_compass/data_raw/bls/oews/<year>/        (cached ZIPs — gitignored)
"""

from __future__ import annotations

import argparse
import io
import os
import sqlite3
import zipfile
from pathlib import Path

import urllib.request

import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "wages_compass" / "data_raw" / "bls" / "oews"
DB_PATH = REPO_ROOT / "wages_compass" / "data_processed" / "bls_benchmark.db"

# ---------------------------------------------------------------------------
# BLS OEWS download URLs
# National:  https://www.bls.gov/oes/special.requests/oesm{yy}nat.zip
# MSA:       https://www.bls.gov/oes/special.requests/oesm{yy}ma.zip
# ---------------------------------------------------------------------------
URL_TEMPLATES = {
    "national": "https://www.bls.gov/oes/special.requests/oesm{yy}nat.zip",
    "msa":      "https://www.bls.gov/oes/special.requests/oesm{yy}ma.zip",
}

# Columns we care about (BLS names vary slightly by year; handled below)
WAGE_COLS = {
    "annual_median": ["a_median", "annual_median"],
    "annual_p25":    ["a_pct25",  "annual_pct25"],
    "annual_p75":    ["a_pct75",  "annual_pct75"],
    "hourly_median": ["h_median", "hourly_median"],
    "hourly_p25":    ["h_pct25",  "hourly_pct25"],
    "hourly_p75":    ["h_pct75",  "hourly_pct75"],
}

# Columns that identify a row
KEY_COLS = {
    "occ_code":  ["occ_code", "occcode"],
    "occ_title": ["occ_title", "occtitle", "occupation_title"],
    "area":      ["area",  "area_code"],
    "area_name": ["area_title", "areaname", "area_name"],
    "naics":     ["naics", "industry_code", "naics_code"],
    "naics_title": ["naics_title", "industry_title"],
    "own_code":  ["own_code", "ownership_code"],
    "tot_emp":   ["tot_emp", "total_employment"],
}


def _pick(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first candidate column name that exists (case-insensitive)."""
    lower = {c.lower(): c for c in df.columns}
    for c in candidates:
        if c.lower() in lower:
            return lower[c.lower()]
    return None


def _download(url: str, dest: Path) -> Path:
    """Download url to dest if not already cached; return dest."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        print(f"  cached: {dest.name}")
        return dest
    print(f"  downloading {url} …", end=" ", flush=True)
    req = urllib.request.Request(
        url, headers={"User-Agent": "research/1.0 dickerbm@gmail.com"}
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    dest.write_bytes(data)
    print(f"done ({len(data) // 1024:,} KB)")
    return dest


def _find_excel_in_zip(zf: zipfile.ZipFile) -> str:
    """Return the name of the first .xlsx/.xls file inside the ZIP."""
    for name in zf.namelist():
        if name.lower().endswith((".xlsx", ".xls")) and not name.startswith("__"):
            return name
    raise FileNotFoundError(f"No Excel file found in ZIP. Contents: {zf.namelist()}")


def _parse_oews_excel(data: bytes, scope: str, year: int) -> pd.DataFrame:
    """Parse raw Excel bytes into a normalised DataFrame."""
    df = pd.read_excel(io.BytesIO(data), sheet_name=0, dtype=str)
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    rows: dict[str, list] = {k: [] for k in list(KEY_COLS) + list(WAGE_COLS) + ["scope", "year"]}

    for canonical, candidates in KEY_COLS.items():
        col = _pick(df, candidates)
        rows[canonical] = df[col].tolist() if col else [""] * len(df)

    for canonical, candidates in WAGE_COLS.items():
        col = _pick(df, candidates)
        if col:
            # BLS uses "*" for suppressed and "#" for not-available — coerce to NULL
            rows[canonical] = pd.to_numeric(df[col].replace({"*": None, "#": None}), errors="coerce").tolist()
        else:
            rows[canonical] = [None] * len(df)

    rows["scope"] = [scope] * len(df)
    rows["year"]  = [year]  * len(df)

    return pd.DataFrame(rows)


def fetch_oews(year: int = 2023, scope: str = "national") -> None:
    if scope not in URL_TEMPLATES:
        raise ValueError(f"scope must be one of {list(URL_TEMPLATES)}")

    yy = str(year)[2:]
    url = URL_TEMPLATES[scope].format(yy=yy)
    zip_path = RAW_DIR / str(year) / f"oesm{yy}{scope[:3]}.zip"

    print(f"\n=== OEWS {year} ({scope}) ===")
    _download(url, zip_path)

    print("  parsing …", end=" ", flush=True)
    with zipfile.ZipFile(zip_path) as zf:
        xlsx_name = _find_excel_in_zip(zf)
        data = zf.read(xlsx_name)
    df = _parse_oews_excel(data, scope, year)
    print(f"{len(df):,} rows")

    # Keep only rows with a valid annual median
    df = df[df["annual_median"].notna()]
    print(f"  rows with annual_median: {len(df):,}")

    # Write to SQLite
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    df.to_sql("oews", con, if_exists="replace", index=False)
    con.execute("CREATE INDEX IF NOT EXISTS idx_oews_occ ON oews(occ_code)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_oews_naics ON oews(naics)")
    con.commit()
    con.close()
    print(f"  saved → {DB_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch BLS OEWS wage data")
    parser.add_argument("--year",  type=int, default=2023)
    parser.add_argument("--scope", default="national", choices=list(URL_TEMPLATES))
    args = parser.parse_args()
    fetch_oews(year=args.year, scope=args.scope)
