#!/usr/bin/env python3
# Month-end percentage change calculator for CSV files.
#
# What it does (per CSV):
#  1) Reads the first column as a date (first row is headers).
#  2) Finds a column that *leniently* matches "Adj. Close" (case-insensitive).
#     - If not found, it can optionally fall back to a column named "Close".
#  3) Picks the last available date in each calendar month (i.e., the row closest to month-end within that month).
#  4) Calculates month-over-month percentage change of the Adj. Close value.
#  5) Sorts the results by month-end date in descending order (newest first).
#  6) Writes out a CSV with two columns: Date, PctChange
#
# Usage:
#   python month_end_changes.py <path> [--recursive] [--output-dir OUTPUT_DIR] [--no-fallback-close]
#
# - <path> may be a CSV file or a directory containing CSV files.
# - By default, if an "Adj. Close"-like column is not found, the script will try "Close".
# - Output files are placed next to each input CSV (or in --output-dir if provided).

import argparse
import os
import sys
import re
from pathlib import Path
from typing import List, Optional, Tuple

import pandas as pd

# -------------------------- Helpers --------------------------

def normalize_col_name(name: str) -> str:
    """Normalize a column name for matching: lowercase, remove non-alphanumeric -> spaces, collapse spaces."""
    s = re.sub(r"[^a-zA-Z0-9]+", " ", str(name).lower()).strip()
    s = re.sub(r"\s+", " ", s)  # collapse multiple spaces
    return s

ADJ_CLOSE_PATTERNS = {
    "adj close",
    "adjusted close",
    "adj_close",
    "adjusted_close",
    "adjclose",
    "adjustedclose",
    "close adj",
    "close adjusted",
}

def is_adj_close_match(col: str) -> bool:
    """Lenient match for 'Adj. Close'. Requires both notions of 'adj/adjusted' and 'close'."""
    s = normalize_col_name(col)
    # direct pattern hits
    if s in ADJ_CLOSE_PATTERNS:
        return True
    tokens = set(s.split())
    has_close = "close" in tokens
    has_adj = ("adj" in tokens) or ("adjusted" in tokens)
    return has_close and has_adj


def find_adj_close_column(columns: List[str]) -> Optional[str]:
    """Return the column name that best matches 'Adj. Close'. If multiple, pick the first."""
    for c in columns:
        if is_adj_close_match(c):
            print (f'[INFO] Found Adj. Close column: {c}')
            return c
    return None


def find_close_fallback(columns: List[str]) -> Optional[str]:
    """Find a reasonable fallback 'Close' column if adjusted close isn't present."""
    for c in columns:
        s = normalize_col_name(c)
        if s == "close":
            return c
    # Some vendors may name it 'closing price', 'close price', etc. Keep it cautious.
    for c in columns:
        s = normalize_col_name(c)
        if "close" in s:
            return c
    return None


def month_end_rows(df: pd.DataFrame, date_col: str, csv_path: Path) -> pd.DataFrame:
    """Select the last available row within each calendar month (i.e., closest to month-end from below)."""
    # Ensure sorted by date ascending
    df = df.sort_values(by=date_col).copy()
    # Period per month
    period = df[date_col].dt.to_period("M")
    # idx of max date within each period
    idx = df.groupby(period)[date_col].idxmax()
    out = df.loc[idx].sort_values(by=date_col)
    #write_csv_output(out, csv_path, Path('data/output/debug'), suffix_name="_debug")
    return out


def compute_pct_change_monthly(df: pd.DataFrame, date_col: str, value_col: str, csv_path: Path) -> pd.DataFrame:
    """Compute month-over-month percentage change for the value_col, keeping only month-end rows."""
    me = month_end_rows(df, date_col, csv_path)
    me["PctChange"] = me[value_col].pct_change()
    # Drop the first NaN change
    me = me.dropna(subset=["PctChange"])  # first row has no previous month
    me["PctChange"] = pd.to_numeric(me["PctChange"], errors="coerce") # ensure values are numeric
    # Keep only the two required columns, sort by date descending
    result = me[[date_col, "PctChange"]].sort_values(by=date_col, ascending=False)
    return result


def parse_dates_first_column(df: pd.DataFrame) -> Tuple[pd.DataFrame, str]:
    """Parse the first column of df as dates, return modified df and the column name.
    Assumes the first column is the date column per requirements.
    """
    date_col = df.columns[0]
    # Try parsing; coerce errors to NaT, then drop NaT rows
    parsed = pd.to_datetime(df[date_col], errors="coerce")
    # If very few parsed, a second attempt without infer_datetime_format
    if parsed.notna().sum() < max(1, int(0.5 * len(df))):
        parsed = pd.to_datetime(df[date_col], errors="coerce")
    df = df.copy()
    df[date_col] = parsed
    df = df.dropna(subset=[date_col])
    return df, date_col

# -------------------------- Main processing --------------------------

def process_csv(csv_path: Path, output_dir: Optional[Path], no_fallback_close: bool = False) -> Optional[Path]:
    """Process a single CSV and write the month-end percentage changes to an output CSV.
    Returns the output path if successful, otherwise None.
    """
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        print(f"[WARN] Failed to read {csv_path}: {e}")
        return None

    # Parse date column
    try:
        df, date_col = parse_dates_first_column(df)
    except Exception as e:
        print(f"[WARN] Failed to parse dates in {csv_path}: {e}")
        return None

    if df.empty:
        print(f"[WARN] No valid date rows after parsing in {csv_path}.")
        return None

    # Find Adj. Close column
    adj_col = find_adj_close_column(list(df.columns))
    value_col = adj_col

    # Fallback to Close if allowed
    if value_col is None and not no_fallback_close:
        value_col = find_close_fallback(list(df.columns))
        if value_col:
            print(f"[INFO] '{csv_path.name}': Using fallback column '{value_col}'.")

    if value_col is None:
        print(f"[WARN] No 'Adj. Close'-like column found in {csv_path} (and fallback disabled/not found).")
        return None

    # Ensure numeric
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df = df.dropna(subset=[value_col])

    if df.empty:
        print(f"[WARN] No valid numeric values in column '{value_col}' for {csv_path}.")
        return None

    # Compute month-end percentage changes
    try:
        result = compute_pct_change_monthly(df, date_col=date_col, value_col=value_col, csv_path=csv_path)
    except Exception as e:
        print(f"[WARN] Failed to compute month-end changes for {csv_path}: {e}")
        return None

    if result.empty:
        print(f"[WARN] No month-over-month changes computed for {csv_path} (insufficient data?).")
        return None
    
    return write_csv_output(result, csv_path, output_dir, suffix_name="")
    
def write_csv_output(result: pd.DataFrame, csv_path: Path, output_dir: Optional[Path], suffix_name: Optional[str]) -> Optional[Path]:
    # Prepare output path
    if output_dir is None:
        output_dir = csv_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    out_name = csv_path.stem + "_month_end_pct_change" + suffix_name + ".csv"
    out_path = output_dir / out_name

    # Write output
    try:
        # Format date as ISO YYYY-MM-DD
        out_df = result.copy()
        out_df[result.columns[0]] = out_df[result.columns[0]].dt.strftime('%Y-%m-%d')
        out_df.to_csv(out_path, index=False)
        print(f"[OK] Wrote: {out_path}")
        return out_path
    except Exception as e:
        print(f"[WARN] Failed to write output for {csv_path}: {e}")
        return None


def find_csvs(path: Path, recursive: bool) -> List[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() == ".csv" else []
    if recursive:
        return [p for p in path.rglob("*.csv")]
    else:
        return [p for p in path.glob("*.csv")]


def main():
    parser = argparse.ArgumentParser(description="Compute month-end percentage changes for Adj. Close in CSVs.")
    parser.add_argument("path", help="CSV file or directory containing CSV files")
    parser.add_argument("--recursive", action="store_true", help="Recurse into subdirectories when path is a directory")
    parser.add_argument("--output-dir", type=str, default=None, help="Directory to place output CSVs (default: alongside each input)")
    parser.add_argument("--no-fallback-close", action="store_true", help="Do not fall back to 'Close' if 'Adj. Close' is not found")

    args = parser.parse_args()

    data_path = Path(args.path)
    output_dir = Path(args.output_dir) if args.output_dir else Path('output')

    csvs = find_csvs(data_path, recursive=args.recursive)
    print(f"[INFO] Found {len(csvs)} CSV file(s) under {data_path}.")

    if not csvs:
        sys.exit(0)

    written = 0
    for csv_path in csvs:
        out = process_csv(csv_path, output_dir=output_dir, no_fallback_close=args.no_fallback_close)
        if out:
            written += 1

    print(f"[INFO] Successfully processed {written}/{len(csvs)} CSV file(s).")

if __name__ == "__main__":
    main()
