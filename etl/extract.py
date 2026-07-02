# ==============================================================================
# EXTRACTION LAYER — extract.py
# ==============================================================================
# Purpose: Load all 9 Olist Brazilian E-Commerce CSV files into pandas
#          DataFrames for downstream transformation.
#
# This is the first stage of the ETL pipeline:
#   EXTRACT (you are here) → Transform → Load
#
# What this script does:
#   1. Defines the expected CSV file names from the Olist dataset
#   2. Validates that all files exist in data/raw/
#   3. Loads each CSV into a pandas DataFrame with appropriate dtypes
#   4. Prints a summary report (row counts, columns, memory usage)
#   5. Returns a dictionary of DataFrames keyed by dataset name
#
# The Olist dataset contains 9 CSV files:
#   - customers     : Customer IDs and locations (city, state, zip)
#   - orders        : Order-level info (status, timestamps)
#   - order_items   : Line items per order (product, seller, price)
#   - order_payments: Payment details (type, installments, value)
#   - order_reviews : Customer reviews (score, comment text)
#   - products      : Product catalog (category, dimensions, weight)
#   - sellers       : Seller IDs and locations
#   - geolocation   : Zip code to lat/lng mapping (~1M rows, many dupes)
#   - category_translation : Portuguese → English category name mapping
# ==============================================================================

import os
import sys
import pandas as pd

# ---- Constants ---------------------------------------------------------------

# Map of friendly dataset names → actual CSV filenames on Kaggle
# This mapping makes it easy to reference datasets by short names
# throughout the rest of the pipeline (e.g., dataframes["orders"])
DATASET_FILES = {
    "customers":            "olist_customers_dataset.csv",
    "orders":               "olist_orders_dataset.csv",
    "order_items":          "olist_order_items_dataset.csv",
    "order_payments":       "olist_order_payments_dataset.csv",
    "order_reviews":        "olist_order_reviews_dataset.csv",
    "products":             "olist_products_dataset.csv",
    "sellers":              "olist_sellers_dataset.csv",
    "geolocation":          "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

# Columns that should be parsed as datetime during CSV loading
# Parsing at load time is more efficient than converting later
DATETIME_COLUMNS = {
    "orders": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_reviews": [
        "review_creation_date",
        "review_answer_timestamp",
    ],
}

# Columns that should be read as strings (not auto-inferred)
# Zip codes and IDs look like numbers but are categorical identifiers
STRING_COLUMNS = {
    "customers": ["customer_zip_code_prefix"],
    "sellers": ["seller_zip_code_prefix"],
    "geolocation": ["geolocation_zip_code_prefix"],
}


def get_data_path():
    """
    Resolves the absolute path to the data/raw/ directory.
    Works regardless of where the script is called from by
    anchoring to the project root (two levels up from etl/).
    """
    # __file__ is etl/extract.py → go up to project root
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, "data", "raw")


def validate_files(data_path):
    """
    Checks that all 9 expected CSV files exist in the data/raw/ directory.
    Returns a list of missing files (empty list = all present).

    This pre-flight check prevents confusing errors mid-pipeline
    when a file is missing — fail fast with a clear message instead.
    """
    missing = []
    for name, filename in DATASET_FILES.items():
        filepath = os.path.join(data_path, filename)
        if not os.path.exists(filepath):
            missing.append(filename)
    return missing


def load_csv(data_path, name, filename):
    """
    Loads a single CSV file into a pandas DataFrame with:
    - Datetime parsing for timestamp columns (if applicable)
    - String dtype enforcement for zip codes and IDs
    - UTF-8 encoding (Olist data contains Portuguese characters)

    Parameters:
        data_path (str): Absolute path to the data/raw/ directory
        name (str): Friendly dataset name (e.g., "orders")
        filename (str): Actual CSV filename

    Returns:
        pd.DataFrame: The loaded DataFrame
    """
    filepath = os.path.join(data_path, filename)

    # Build keyword arguments for pd.read_csv dynamically
    read_kwargs = {
        "filepath_or_buffer": filepath,
        "encoding": "utf-8",  # Olist has Portuguese characters (accents, tildes)
    }

    # Parse datetime columns at load time — more efficient than post-load conversion
    if name in DATETIME_COLUMNS:
        read_kwargs["parse_dates"] = DATETIME_COLUMNS[name]

    # Force certain columns to be read as strings, not integers
    # e.g., zip code "01234" would lose the leading zero if read as int
    if name in STRING_COLUMNS:
        read_kwargs["dtype"] = {col: str for col in STRING_COLUMNS[name]}

    df = pd.read_csv(**read_kwargs)

    return df


def print_extraction_report(dataframes):
    """
    Prints a formatted summary of all loaded DataFrames.
    Useful for quick validation that extraction went as expected.

    Shows:
    - Dataset name, row count, column count
    - Total rows across all datasets
    - Memory usage estimate
    """
    print("\n" + "=" * 70)
    print("EXTRACTION REPORT")
    print("=" * 70)

    total_rows = 0
    total_memory_mb = 0.0

    # Header row for the summary table
    print(f"{'Dataset':<25} {'Rows':>10} {'Columns':>10} {'Memory (MB)':>12}")
    print("-" * 60)

    for name, df in dataframes.items():
        rows = len(df)
        cols = len(df.columns)
        # deep=True counts the actual memory of object (string) columns
        memory_mb = df.memory_usage(deep=True).sum() / (1024 * 1024)

        total_rows += rows
        total_memory_mb += memory_mb

        print(f"{name:<25} {rows:>10,} {cols:>10} {memory_mb:>11.2f}")

    print("-" * 60)
    print(f"{'TOTAL':<25} {total_rows:>10,} {'':>10} {total_memory_mb:>11.2f}")
    print("=" * 70)


def extract():
    """
    Main extraction function — the public API of this module.

    Orchestrates the full extraction process:
    1. Resolve data directory path
    2. Validate all CSV files exist
    3. Load each CSV into a DataFrame
    4. Print extraction summary report
    5. Return dictionary of DataFrames

    Returns:
        dict: Dictionary mapping dataset names to DataFrames
              e.g., {"orders": pd.DataFrame, "customers": pd.DataFrame, ...}

    Raises:
        SystemExit: If any CSV files are missing from data/raw/
    """
    data_path = get_data_path()

    print(f"\n[EXTRACT] Loading CSVs from: {data_path}")

    # ---- Step 1: Validate that all files exist ----
    missing = validate_files(data_path)
    if missing:
        print("\n[ERROR] The following CSV files are missing from data/raw/:")
        for f in missing:
            print(f"  - {f}")
        print("\nPlease download the Olist dataset from Kaggle and place all")
        print("CSV files in the data/raw/ directory.")
        print("URL: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce")
        sys.exit(1)

    # ---- Step 2: Load each CSV into a DataFrame ----
    dataframes = {}
    for name, filename in DATASET_FILES.items():
        print(f"  Loading {filename}...", end=" ")
        df = load_csv(data_path, name, filename)
        dataframes[name] = df
        print(f"✓ ({len(df):,} rows)")

    # ---- Step 3: Print summary report ----
    print_extraction_report(dataframes)

    print("[EXTRACT] Extraction complete.\n")

    return dataframes


# ==============================================================================
# Allow running this script standalone for testing:
#   python -m etl.extract
# ==============================================================================
if __name__ == "__main__":
    dfs = extract()

    # When run standalone, also print column names for each dataset
    # Helpful for exploring the data before writing transformations
    print("\n" + "=" * 70)
    print("COLUMN DETAILS")
    print("=" * 70)
    for name, df in dfs.items():
        print(f"\n--- {name} ---")
        print(f"Columns: {list(df.columns)}")
        # Show first 2 rows as a quick sanity check
        print(df.head(2).to_string(index=False))
