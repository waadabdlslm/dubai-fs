"""Clean Dubai Land Department transactions into a table of flat market sales.

Run from the project root:

    python src/clean.py

Reads data/raw/real-estate-transactions*.csv and writes data/processed/flat_sales.parquet.
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT_PATH = ROOT / "data" / "processed" / "flat_sales.parquet"

COLS = [
    "transaction_id", "instance_date", "trans_group_en", "procedure_name_en",
    "reg_type_en", "property_type_en", "property_sub_type_en", "property_usage_en",
    "rooms_en", "has_parking", "procedure_area", "actual_worth", "meter_sale_price",
    "rent_value", "meter_rent_price", "area_name_en", "master_project_en",
    "project_name_en", "building_name_en", "nearest_metro_en", "nearest_mall_en",
    "nearest_landmark_en",
]

# Basic cleaning
MIN_DATE = "2010-01-01"
USAGE_FIXES = {"أخرى": "Other"}  # Arabic for "Other"; these rows have the en/ar labels swapped

# Flat market sales
MARKET_PROCEDURES = ["Sell - Pre registration", "Sell", "Delayed Sell", "Sale On Payment Plan"]
NOT_FLAT_ROOMS = ["Shop", "Office"]
FOUR_PLUS = ["4 B/R", "5 B/R", "6 B/R", "7 B/R", "8 B/R", "9 B/R", "PENTHOUSE"]
BEDROOMS = ["Studio", "1 B/R", "2 B/R", "3 B/R", "4+ B/R"]

# Outliers
MIN_PPM2, MAX_PPM2 = 500, 150_000  # AED per m²
MIN_AREA_M2 = 10
MAX_SIZE_M2 = {"Studio": 150, "1 B/R": 250, "2 B/R": 400, "3 B/R": 750, "4+ B/R": 1_500}
MIN_GROUP_SALES = 30  # per area and year
LOW_Q, HIGH_Q = 0.01, 0.99
GROUP = ["area_name_en", "year"]


def load_raw(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    """Read every raw export, stack them and drop repeated transaction ids."""
    files = sorted(raw_dir.glob("real-estate-transactions*.csv"))
    if not files:
        raise FileNotFoundError(f"no real-estate-transactions*.csv files in {raw_dir}")
    df = pd.concat(
        [pd.read_csv(f, usecols=COLS, parse_dates=["instance_date"], low_memory=False) for f in files],
        ignore_index=True,
    )
    return df.drop_duplicates(subset="transaction_id").reset_index(drop=True)


def basic_clean(df: pd.DataFrame) -> pd.DataFrame:
    """Fix the swapped usage label and drop transactions before MIN_DATE."""
    df = df.assign(property_usage_en=df["property_usage_en"].replace(USAGE_FIXES))
    return df[df["instance_date"] >= MIN_DATE].reset_index(drop=True)


def select_flats(df: pd.DataFrame) -> pd.DataFrame:
    """Keep residential flat market sales and add price_per_m2 and bedrooms."""
    is_flat = (
        (df["trans_group_en"] == "Sales")
        & df["procedure_name_en"].isin(MARKET_PROCEDURES)
        & (df["property_type_en"] == "Unit")
        & (df["property_sub_type_en"] == "Flat")
        & (df["property_usage_en"] == "Residential")
        & ~df["rooms_en"].isin(NOT_FLAT_ROOMS)
    )
    sales = df[is_flat & (df["actual_worth"] > 0) & (df["procedure_area"] > 0)].copy()
    sales["price_per_m2"] = sales["actual_worth"] / sales["procedure_area"]
    sales["bedrooms"] = sales["rooms_en"].mask(sales["rooms_en"].isin(FOUR_PLUS), "4+ B/R")
    return sales[sales["bedrooms"].isin(BEDROOMS)]  # drops "Single Room" and missing bedrooms


def remove_outliers(sales: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Fixed bounds, then a minimum area-year size, then a percentile trim per area and year.

    Returns the cleaned sales and the row count after each step.
    """
    counts = {"start": len(sales)}

    plausible = sales[
        sales["price_per_m2"].between(MIN_PPM2, MAX_PPM2)
        & (sales["procedure_area"] >= MIN_AREA_M2)
        & (sales["procedure_area"] <= sales["bedrooms"].map(MAX_SIZE_M2))
    ].copy()
    plausible["year"] = plausible["instance_date"].dt.year
    counts["fixed_bounds"] = len(plausible)

    group_n = plausible.groupby(GROUP)["price_per_m2"].transform("size")
    enough = plausible[group_n >= MIN_GROUP_SALES]
    counts["min_group_size"] = len(enough)
    sizes = plausible.groupby(GROUP).size()
    counts["small_groups"] = int((sizes < MIN_GROUP_SALES).sum())
    counts["groups"] = len(sizes)

    by_group = enough.groupby(GROUP)["price_per_m2"]
    lo = by_group.transform("quantile", LOW_Q)
    hi = by_group.transform("quantile", HIGH_Q)
    cleaned = enough[enough["price_per_m2"].between(lo, hi)].copy()
    counts["area_year_trim"] = len(cleaned)

    return cleaned, counts


def add_features(sales: pd.DataFrame) -> pd.DataFrame:
    """Add model variables that are not part of the cleaning itself."""
    return sales.assign(off_plan=(sales["reg_type_en"] == "Off-Plan Properties").astype(int))


def build(raw_dir: Path = RAW_DIR, verbose: bool = True) -> pd.DataFrame:
    """Run the full pipeline from raw CSVs to cleaned flat sales."""
    df = basic_clean(load_raw(raw_dir))
    sales, counts = remove_outliers(select_flats(df))
    sales = add_features(sales).reset_index(drop=True)
    if verbose:
        print(f"transactions from {MIN_DATE}:  {len(df):,}")
        print(f"flat market sales:        {counts['start']:,}")
        print(f"after fixed bounds:       {counts['fixed_bounds']:,} (dropped {counts['start'] - counts['fixed_bounds']:,})")
        print(f"after min group size:     {counts['min_group_size']:,} (dropped {counts['fixed_bounds'] - counts['min_group_size']:,} "
              f"in {counts['small_groups']:,} of {counts['groups']:,} area-years)")
        print(f"after area-year trim:     {counts['area_year_trim']:,} (dropped {counts['min_group_size'] - counts['area_year_trim']:,})")
    return sales


def main() -> None:
    sales = build()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    sales.to_parquet(OUT_PATH, index=False)
    print(f"saved {len(sales):,} rows x {sales.shape[1]} columns to {OUT_PATH.relative_to(ROOT)} "
          f"({OUT_PATH.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
