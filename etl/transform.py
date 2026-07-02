# ==============================================================================
# TRANSFORMATION LAYER — transform.py
# ==============================================================================
# Purpose: Clean, validate, join, and reshape the raw Olist DataFrames into
#          a star schema ready for loading into MySQL.
#
# This is the second stage of the ETL pipeline:
#   Extract → TRANSFORM (you are here) → Load
#
# What this script does (in order):
#   1. Clean each raw table (nulls, duplicates, type casting)
#   2. Handle Olist-specific data quality issues
#   3. Join all tables into a single denormalized DataFrame
#   4. Engineer new features (delivery_days, is_late_delivery, etc.)
#   5. Split the denormalized data into star schema tables:
#      - dim_customer, dim_product, dim_seller, dim_date, dim_payment
#      - fact_orders (at order-item grain)
#
# Star Schema Design:
#   The fact table is at the ORDER-ITEM grain — one row per item in an order.
#   This is the most analytically useful grain because:
#   - Orders can contain multiple products from different sellers
#   - Price and freight are per item, not per order
#   - It enables product-level and seller-level analysis
# ==============================================================================

import pandas as pd
import numpy as np


# ==============================================================================
# SECTION 1: INDIVIDUAL TABLE CLEANING
# ==============================================================================
# Each function below cleans one raw table. The cleaning steps address
# known data quality issues in the Olist dataset, documented at:
# https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
# ==============================================================================


def clean_customers(df):
    """
    Clean the customers dataset.

    Known issues:
    - customer_id is unique per order (anonymized), but customer_unique_id
      identifies the same person across orders — needed for retention analysis
    - Some city names have inconsistent casing (e.g., "sao paulo" vs "Sao Paulo")

    Columns: customer_id, customer_unique_id, customer_zip_code_prefix,
             customer_city, customer_state
    """
    df = df.copy()

    # Remove rows where the primary key (customer_id) is null — can't link to orders
    df = df.dropna(subset=["customer_id"])

    # Standardize city names to title case for consistent grouping
    # "sao paulo" and "Sao Paulo" should be treated as the same city
    df["customer_city"] = df["customer_city"].str.strip().str.title()

    # State codes should be uppercase (e.g., "SP", "RJ")
    df["customer_state"] = df["customer_state"].str.strip().str.upper()

    # Fill any remaining null location fields with "Unknown"
    # Dropping these rows would lose valid order data
    df["customer_city"] = df["customer_city"].fillna("Unknown")
    df["customer_state"] = df["customer_state"].fillna("Unknown")

    # Drop exact duplicate rows (same customer appearing twice)
    df = df.drop_duplicates(subset=["customer_id"])

    print(f"    [customers] {len(df):,} rows after cleaning")
    return df


def clean_orders(df):
    """
    Clean the orders dataset.

    Known issues:
    - order_approved_at can be null (order placed but never approved)
    - order_delivered_carrier_date can be null (not yet shipped)
    - order_delivered_customer_date can be null (not yet delivered)
    - order_status has 8 possible values; some are rare edge cases

    Valid statuses we keep: delivered, shipped, invoiced, processing,
    created, approved. We drop: canceled, unavailable (not useful for analysis).
    """
    df = df.copy()

    # Remove rows with no order_id — these are unusable
    df = df.dropna(subset=["order_id"])

    # Ensure all timestamp columns are datetime type
    # extract.py already parses these, but this is a safety net
    timestamp_cols = [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ]
    for col in timestamp_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # Normalize order_status to lowercase for consistent filtering
    df["order_status"] = df["order_status"].str.strip().str.lower()

    # Filter out canceled and unavailable orders
    # These don't represent completed transactions and skew revenue analysis
    valid_statuses = ["delivered", "shipped", "invoiced", "processing",
                      "created", "approved"]
    initial_count = len(df)
    df = df[df["order_status"].isin(valid_statuses)]
    dropped = initial_count - len(df)
    if dropped > 0:
        print(f"    [orders] Dropped {dropped:,} canceled/unavailable orders")

    # Drop duplicate order_ids (shouldn't exist, but defensive coding)
    df = df.drop_duplicates(subset=["order_id"])

    print(f"    [orders] {len(df):,} rows after cleaning")
    return df


def clean_order_items(df):
    """
    Clean the order items dataset.

    This table is at the order-item grain: one row per product in an order.
    An order with 3 products has 3 rows here.

    Columns: order_id, order_item_id, product_id, seller_id, shipping_limit_date,
             price, freight_value
    """
    df = df.copy()

    # Remove rows missing critical keys — can't join without these
    df = df.dropna(subset=["order_id", "product_id", "seller_id"])

    # Ensure price and freight are numeric (defensive — should already be float)
    df["price"] = pd.to_numeric(df["price"], errors="coerce").fillna(0.0)
    df["freight_value"] = pd.to_numeric(df["freight_value"], errors="coerce").fillna(0.0)

    # Parse shipping_limit_date as datetime
    if "shipping_limit_date" in df.columns:
        df["shipping_limit_date"] = pd.to_datetime(
            df["shipping_limit_date"], errors="coerce"
        )

    # Drop exact duplicate rows
    df = df.drop_duplicates()

    print(f"    [order_items] {len(df):,} rows after cleaning")
    return df


def clean_order_payments(df):
    """
    Clean the order payments dataset.

    Known issues:
    - One order can have MULTIPLE payment rows (split payments)
      e.g., part credit card + part voucher
    - payment_sequential tracks the order of payment methods within one order
    - We need to aggregate this to one row per order for the fact table

    Strategy: For each order, we:
    1. Sum total payment_value
    2. Take the payment_type with the highest value (dominant method)
    3. Take the max payment_installments
    """
    df = df.copy()

    # Remove rows with no order_id
    df = df.dropna(subset=["order_id"])

    # Ensure payment_value is numeric
    df["payment_value"] = pd.to_numeric(df["payment_value"], errors="coerce").fillna(0.0)
    df["payment_installments"] = pd.to_numeric(
        df["payment_installments"], errors="coerce"
    ).fillna(1).astype(int)

    # Normalize payment_type to lowercase
    df["payment_type"] = df["payment_type"].str.strip().str.lower()

    # ---- Aggregate to one row per order ----
    # Step 1: Find the dominant payment type (highest value) per order
    # Sort by payment_value descending, then take first per order
    dominant_type = (
        df.sort_values("payment_value", ascending=False)
        .drop_duplicates(subset=["order_id"], keep="first")[["order_id", "payment_type"]]
    )

    # Step 2: Aggregate payment_value (sum) and installments (max) per order
    agg = (
        df.groupby("order_id", as_index=False)
        .agg(
            payment_value=("payment_value", "sum"),
            payment_installments=("payment_installments", "max"),
        )
    )

    # Step 3: Merge dominant type back onto the aggregated data
    payments_clean = agg.merge(dominant_type, on="order_id", how="left")

    print(f"    [order_payments] {len(payments_clean):,} rows after aggregation (1 per order)")
    return payments_clean


def clean_order_reviews(df):
    """
    Clean the order reviews dataset.

    Known issues:
    - Some orders have multiple reviews (customer edited their review)
    - review_comment_title and review_comment_message are often null
      (customer left a score but no text)
    - review_score is 1-5 integer

    Strategy: Keep only the latest review per order (by review_answer_timestamp).
    """
    df = df.copy()

    # Remove rows with no order_id
    df = df.dropna(subset=["order_id"])

    # Ensure review_score is numeric (1-5)
    df["review_score"] = pd.to_numeric(df["review_score"], errors="coerce")

    # Fill null review text with empty strings (not dropping — score is still useful)
    df["review_comment_title"] = df["review_comment_title"].fillna("")
    df["review_comment_message"] = df["review_comment_message"].fillna("")

    # Parse review timestamps
    for col in ["review_creation_date", "review_answer_timestamp"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # Deduplicate: keep the latest review per order
    # Sort by answer timestamp descending, keep first occurrence per order_id
    df = (
        df.sort_values("review_answer_timestamp", ascending=False)
        .drop_duplicates(subset=["order_id"], keep="first")
    )

    # We only need order_id and review_score for the fact table
    # (review text could be used for NLP, but that's out of scope)
    reviews_clean = df[["order_id", "review_score"]].copy()

    print(f"    [order_reviews] {len(reviews_clean):,} rows after dedup (1 per order)")
    return reviews_clean


def clean_products(df, category_translation_df):
    """
    Clean the products dataset and translate category names to English.

    Known issues:
    - product_category_name is in Portuguese
    - Some products have null category names
    - Physical dimensions (weight, length, height, width) have some nulls
    - product_name_lenght [sic] and product_description_lenght [sic]
      are misspelled in the original dataset (Kaggle typo)

    We join with the category_translation table here (during cleaning)
    rather than in the main join step — keeps the join logic simpler.
    """
    df = df.copy()

    # Remove rows with no product_id
    df = df.dropna(subset=["product_id"])

    # ---- Translate Portuguese category names to English ----
    # The translation table maps: product_category_name → product_category_name_english
    df = df.merge(
        category_translation_df,
        on="product_category_name",
        how="left",  # Left join: keep products even if no translation exists
    )

    # Use English name if available, otherwise keep Portuguese, otherwise "unknown"
    df["product_category"] = (
        df["product_category_name_english"]
        .fillna(df["product_category_name"])
        .fillna("unknown")
    )

    # Clean up category names — replace underscores with spaces, title case
    df["product_category"] = (
        df["product_category"]
        .str.replace("_", " ", regex=False)
        .str.strip()
        .str.title()
    )

    # ---- Fill null physical dimensions with median values ----
    # Dropping these rows would lose valid order data
    # Median is more robust than mean for skewed distributions (weight, size)
    dimension_cols = [
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ]
    for col in dimension_cols:
        if col in df.columns:
            median_val = df[col].median()
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(median_val)

    # ---- Handle the misspelled column names from Kaggle ----
    # "product_name_lenght" → we keep the original name for compatibility
    # but fill nulls with 0
    for col in ["product_name_lenght", "product_description_lenght", "product_photos_qty"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    # Select only the columns we need going forward
    products_clean = df[[
        "product_id",
        "product_category",
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ]].copy()

    # Rename misspelled columns to correct English
    products_clean = products_clean.rename(columns={
        "product_name_lenght": "product_name_length",
        "product_description_lenght": "product_description_length",
    })

    # Drop duplicate product_ids
    products_clean = products_clean.drop_duplicates(subset=["product_id"])

    print(f"    [products] {len(products_clean):,} rows after cleaning + translation")
    return products_clean


def clean_sellers(df):
    """
    Clean the sellers dataset.

    Columns: seller_id, seller_zip_code_prefix, seller_city, seller_state
    Similar cleaning to customers — standardize city/state formatting.
    """
    df = df.copy()

    # Remove rows with no seller_id
    df = df.dropna(subset=["seller_id"])

    # Standardize location names
    df["seller_city"] = df["seller_city"].str.strip().str.title().fillna("Unknown")
    df["seller_state"] = df["seller_state"].str.strip().str.upper().fillna("Unknown")

    # Drop duplicate sellers
    df = df.drop_duplicates(subset=["seller_id"])

    print(f"    [sellers] {len(df):,} rows after cleaning")
    return df


def clean_geolocation(df):
    """
    Clean the geolocation dataset.

    Known issues:
    - This table has ~1 MILLION rows but only ~19K unique zip codes
    - The massive duplication is because each zip code has multiple
      lat/lng points (one per delivery address within that zip code)
    - We deduplicate to one row per zip code using average lat/lng

    Note: We don't join geolocation into the fact table (it would bloat it).
    It's cleaned here for completeness and could be used in future geo analysis.
    """
    df = df.copy()

    # Aggregate to one row per zip code: average lat/lng
    geo_clean = (
        df.groupby(
            ["geolocation_zip_code_prefix", "geolocation_city", "geolocation_state"],
            as_index=False,
        )
        .agg(
            geolocation_lat=("geolocation_lat", "mean"),
            geolocation_lng=("geolocation_lng", "mean"),
        )
    )

    # Further deduplicate: one zip code may span multiple cities
    # Keep the first city/state combination per zip code
    geo_clean = geo_clean.drop_duplicates(
        subset=["geolocation_zip_code_prefix"], keep="first"
    )

    initial = len(df)
    print(f"    [geolocation] {initial:,} → {len(geo_clean):,} rows after dedup "
          f"({initial - len(geo_clean):,} duplicates removed)")
    return geo_clean


# ==============================================================================
# SECTION 2: MULTI-TABLE JOIN (DENORMALIZATION)
# ==============================================================================
# Join all cleaned tables into a single wide DataFrame.
# This is the "denormalized" form — one row per order-item with all attributes.
# We then split this back into star schema tables in Section 3.
# ==============================================================================


def join_tables(orders, order_items, products, sellers, customers, payments, reviews):
    """
    Join all cleaned DataFrames into a single denormalized table.

    Join order (left to right):
    1. order_items (base — defines the grain: one row per item)
    2. orders (order-level info: status, timestamps)
    3. products (product attributes: category, dimensions)
    4. sellers (seller location)
    5. customers (customer location)
    6. payments (aggregated: total value, dominant type, max installments)
    7. reviews (one score per order)

    We use LEFT joins throughout to preserve all order items even if
    some related data is missing (e.g., no review yet).
    """
    print("\n  [JOIN] Building denormalized table...")

    # Start with order_items as the base (defines our grain)
    merged = order_items.copy()
    print(f"    Base: order_items = {len(merged):,} rows")

    # Join orders — brings in timestamps, status, customer_id
    merged = merged.merge(orders, on="order_id", how="inner")
    # Inner join here: we only want items from valid orders (non-canceled)
    print(f"    + orders (inner) = {len(merged):,} rows")

    # Join products — brings in category, dimensions
    merged = merged.merge(products, on="product_id", how="left")
    print(f"    + products (left) = {len(merged):,} rows")

    # Join sellers — brings in seller location
    merged = merged.merge(sellers, on="seller_id", how="left")
    print(f"    + sellers (left) = {len(merged):,} rows")

    # Join customers — brings in customer location
    merged = merged.merge(customers, on="customer_id", how="left")
    print(f"    + customers (left) = {len(merged):,} rows")

    # Join payments — brings in payment_value, payment_type, installments
    merged = merged.merge(payments, on="order_id", how="left")
    print(f"    + payments (left) = {len(merged):,} rows")

    # Join reviews — brings in review_score
    merged = merged.merge(reviews, on="order_id", how="left")
    print(f"    + reviews (left) = {len(merged):,} rows")

    print(f"  [JOIN] Denormalized table: {len(merged):,} rows × {len(merged.columns)} columns")

    return merged


# ==============================================================================
# SECTION 3: FEATURE ENGINEERING
# ==============================================================================
# Calculate derived columns that add analytical value to the fact table.
# These are computed once during transformation — not at query time.
# ==============================================================================


def engineer_features(df):
    """
    Add calculated columns to the denormalized DataFrame.

    New columns:
    - delivery_days: Actual delivery time in days
      (order_delivered_customer_date - order_purchase_timestamp)
    - estimated_vs_actual_days: Difference between estimated and actual delivery
      Positive = delivered early, Negative = delivered late
    - is_late_delivery: Boolean flag (1 if delivered after estimate, 0 otherwise)
      Pre-computed for efficient GROUP BY in analytics queries
    """
    df = df.copy()

    print("\n  [FEATURES] Engineering new columns...")

    # ---- delivery_days ----
    # How many days from purchase to delivery (actual)
    # Only meaningful for delivered orders (others will be NaN)
    df["delivery_days"] = (
        df["order_delivered_customer_date"] - df["order_purchase_timestamp"]
    ).dt.total_seconds() / (24 * 3600)  # Convert seconds to days

    # Round to 1 decimal place for readability (e.g., 7.3 days)
    df["delivery_days"] = df["delivery_days"].round(1)

    # ---- estimated_vs_actual_days ----
    # Positive = delivered EARLY (good), Negative = delivered LATE (bad)
    # Example: estimated May 10, delivered May 7 → +3 days early
    # Example: estimated May 10, delivered May 13 → -3 days late
    df["estimated_vs_actual_days"] = (
        df["order_estimated_delivery_date"] - df["order_delivered_customer_date"]
    ).dt.total_seconds() / (24 * 3600)

    df["estimated_vs_actual_days"] = df["estimated_vs_actual_days"].round(1)

    # ---- is_late_delivery ----
    # 1 if actual delivery date > estimated delivery date (late)
    # 0 if on time or early
    # NaN if delivery hasn't happened yet (we'll fill with 0)
    df["is_late_delivery"] = np.where(
        df["order_delivered_customer_date"] > df["order_estimated_delivery_date"],
        1,  # Late
        0,  # On time or early
    )

    # For undelivered orders, mark as 0 (not late yet)
    # The NaN from the np.where (when both dates are NaT) becomes 0
    df["is_late_delivery"] = df["is_late_delivery"].fillna(0).astype(int)

    # Fill remaining NaN delivery metrics with 0 for undelivered orders
    df["delivery_days"] = df["delivery_days"].fillna(0.0)
    df["estimated_vs_actual_days"] = df["estimated_vs_actual_days"].fillna(0.0)

    # Fill null review_score with 0 (no review submitted)
    df["review_score"] = df["review_score"].fillna(0).astype(int)

    # Fill null payment_value with 0
    df["payment_value"] = df["payment_value"].fillna(0.0)

    late_count = df["is_late_delivery"].sum()
    total_delivered = (df["order_status"] == "delivered").sum()
    print(f"    delivery_days: computed for {total_delivered:,} delivered orders")
    print(f"    is_late_delivery: {late_count:,} late deliveries flagged")

    return df


# ==============================================================================
# SECTION 4: BUILD STAR SCHEMA TABLES
# ==============================================================================
# Split the denormalized DataFrame into dimension and fact tables.
# Each dimension gets a surrogate key (integer, starting from 1).
#
# Why surrogate keys?
#   - Consistent integer keys are faster for JOINs than long string IDs
#   - They decouple the warehouse from source system ID changes
#   - Standard data warehousing practice (Kimball methodology)
# ==============================================================================


def build_dim_customer(df):
    """
    Build the customer dimension table.

    Grain: One row per unique customer.
    Uses customer_unique_id (not customer_id) because customer_id changes
    per order in the Olist dataset, while customer_unique_id is the real
    person identifier.

    Columns:
    - customer_key (surrogate, auto-increment)
    - customer_unique_id (natural key from source)
    - customer_city
    - customer_state
    """
    dim = (
        df[["customer_unique_id", "customer_city", "customer_state"]]
        .drop_duplicates(subset=["customer_unique_id"])
        .reset_index(drop=True)
    )

    # Create surrogate key starting from 1
    dim.insert(0, "customer_key", range(1, len(dim) + 1))

    print(f"    dim_customer: {len(dim):,} unique customers")
    return dim


def build_dim_product(df):
    """
    Build the product dimension table.

    Grain: One row per unique product.

    Columns:
    - product_key (surrogate)
    - product_id (natural key)
    - product_category (English name)
    - product_name_length, product_description_length, product_photos_qty
    - product_weight_g, product_length_cm, product_height_cm, product_width_cm
    """
    product_cols = [
        "product_id",
        "product_category",
        "product_name_length",
        "product_description_length",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ]

    # Only include columns that exist (defensive coding)
    available_cols = [c for c in product_cols if c in df.columns]

    dim = (
        df[available_cols]
        .drop_duplicates(subset=["product_id"])
        .reset_index(drop=True)
    )

    dim.insert(0, "product_key", range(1, len(dim) + 1))

    print(f"    dim_product: {len(dim):,} unique products")
    return dim


def build_dim_seller(df):
    """
    Build the seller dimension table.

    Grain: One row per unique seller.

    Columns:
    - seller_key (surrogate)
    - seller_id (natural key)
    - seller_city
    - seller_state
    """
    dim = (
        df[["seller_id", "seller_city", "seller_state"]]
        .drop_duplicates(subset=["seller_id"])
        .reset_index(drop=True)
    )

    dim.insert(0, "seller_key", range(1, len(dim) + 1))

    print(f"    dim_seller: {len(dim):,} unique sellers")
    return dim


def build_dim_date(df):
    """
    Build the date dimension table.

    Grain: One row per unique calendar date.
    Generated from unique order_purchase_timestamp dates.

    This is a classic date dimension used in star schemas — it enables
    time-based slicing (by month, quarter, day of week, etc.) without
    date functions in every query.

    Columns:
    - date_key (surrogate, format: YYYYMMDD integer for readability)
    - full_date (the actual date)
    - year, quarter, month, month_name
    - day, day_of_week, day_name, week_number
    - is_weekend (1 if Saturday/Sunday, else 0)
    """
    # Extract unique dates from order purchase timestamps
    dates = df["order_purchase_timestamp"].dropna().dt.date.unique()
    dates = pd.DataFrame({"full_date": sorted(dates)})
    dates["full_date"] = pd.to_datetime(dates["full_date"])

    # ---- Generate date attributes ----
    # date_key as YYYYMMDD integer (e.g., 20170101) — human-readable surrogate
    dates["date_key"] = dates["full_date"].dt.strftime("%Y%m%d").astype(int)

    dates["year"] = dates["full_date"].dt.year
    dates["quarter"] = dates["full_date"].dt.quarter
    dates["month"] = dates["full_date"].dt.month
    dates["month_name"] = dates["full_date"].dt.strftime("%B")  # "January", "February", ...
    dates["day"] = dates["full_date"].dt.day
    dates["day_of_week"] = dates["full_date"].dt.dayofweek  # 0=Monday, 6=Sunday
    dates["day_name"] = dates["full_date"].dt.strftime("%A")  # "Monday", "Tuesday", ...
    dates["week_number"] = dates["full_date"].dt.isocalendar().week.astype(int)
    dates["is_weekend"] = dates["day_of_week"].isin([5, 6]).astype(int)  # Sat=5, Sun=6

    # Reorder columns: date_key first
    cols = ["date_key", "full_date", "year", "quarter", "month", "month_name",
            "day", "day_of_week", "day_name", "week_number", "is_weekend"]
    dates = dates[cols].reset_index(drop=True)

    print(f"    dim_date: {len(dates):,} unique dates")
    return dates


def build_dim_payment(df):
    """
    Build the payment dimension table.

    Grain: One row per unique (payment_type, payment_installments) combination.
    This captures the method and structure of payment.

    Columns:
    - payment_key (surrogate)
    - payment_type (credit_card, boleto, voucher, debit_card)
    - payment_installments (1-24)
    """
    # Fill nulls before grouping
    df_pay = df[["payment_type", "payment_installments"]].copy()
    df_pay["payment_type"] = df_pay["payment_type"].fillna("unknown")
    df_pay["payment_installments"] = df_pay["payment_installments"].fillna(1).astype(int)

    dim = (
        df_pay
        .drop_duplicates()
        .reset_index(drop=True)
    )

    dim.insert(0, "payment_key", range(1, len(dim) + 1))

    print(f"    dim_payment: {len(dim):,} unique payment combinations")
    return dim


def build_fact_orders(df, dim_customer, dim_product, dim_seller, dim_date, dim_payment):
    """
    Build the fact table by mapping natural keys to surrogate keys.

    Grain: One row per order-item (same as the denormalized table).

    The fact table contains:
    - Surrogate foreign keys linking to each dimension
    - Measures: price, freight_value, payment_value, review_score
    - Calculated metrics: delivery_days, estimated_vs_actual_days, is_late_delivery
    - Degenerate dimensions: order_id, order_item_id, order_status
      (These are kept on the fact table because they don't warrant their own dimension)
    """
    fact = df.copy()

    print("\n    [fact_orders] Mapping surrogate keys...")

    # ---- Map customer_unique_id → customer_key ----
    customer_map = dim_customer.set_index("customer_unique_id")["customer_key"]
    fact["customer_key"] = fact["customer_unique_id"].map(customer_map)

    # ---- Map product_id → product_key ----
    product_map = dim_product.set_index("product_id")["product_key"]
    fact["product_key"] = fact["product_id"].map(product_map)

    # ---- Map seller_id → seller_key ----
    seller_map = dim_seller.set_index("seller_id")["seller_key"]
    fact["seller_key"] = fact["seller_id"].map(seller_map)

    # ---- Map order_purchase_timestamp → date_key ----
    # Convert purchase timestamp to YYYYMMDD integer to match dim_date
    fact["date_key"] = (
        fact["order_purchase_timestamp"]
        .dt.strftime("%Y%m%d")
        .astype(float)  # float first to handle NaN
        .astype("Int64")  # Nullable integer
    )

    # ---- Map (payment_type, payment_installments) → payment_key ----
    # Create a composite key for lookup
    fact["_pay_lookup"] = (
        fact["payment_type"].fillna("unknown").astype(str) + "_"
        + fact["payment_installments"].fillna(1).astype(int).astype(str)
    )
    dim_payment["_pay_lookup"] = (
        dim_payment["payment_type"].astype(str) + "_"
        + dim_payment["payment_installments"].astype(int).astype(str)
    )
    payment_map = dim_payment.set_index("_pay_lookup")["payment_key"]
    fact["payment_key"] = fact["_pay_lookup"].map(payment_map)

    # Clean up the temporary lookup column from dim_payment
    dim_payment.drop(columns=["_pay_lookup"], inplace=True)

    # ---- Select final fact table columns ----
    fact_columns = [
        "order_id",
        "order_item_id",
        "customer_key",
        "product_key",
        "seller_key",
        "date_key",
        "payment_key",
        "price",
        "freight_value",
        "payment_value",
        "review_score",
        "delivery_days",
        "estimated_vs_actual_days",
        "is_late_delivery",
        "order_status",
    ]

    fact = fact[fact_columns].reset_index(drop=True)

    # Add surrogate primary key for the fact table
    fact.insert(0, "order_key", range(1, len(fact) + 1))

    # ---- Fill any remaining null foreign keys with -1 (unknown) ----
    # This is a standard DW practice — unknown dimension members
    fk_cols = ["customer_key", "product_key", "seller_key", "date_key", "payment_key"]
    for col in fk_cols:
        null_count = fact[col].isna().sum()
        if null_count > 0:
            print(f"    WARNING: {null_count:,} null {col} values → filled with -1")
        fact[col] = fact[col].fillna(-1).astype(int)

    print(f"    fact_orders: {len(fact):,} rows (order-item grain)")
    return fact


# ==============================================================================
# SECTION 5: MAIN TRANSFORM FUNCTION
# ==============================================================================
# Orchestrates all cleaning, joining, feature engineering, and schema building.
# This is the public API called by run_pipeline.py.
# ==============================================================================


def transform(dataframes):
    """
    Main transformation function — the public API of this module.

    Takes the dictionary of raw DataFrames from extract() and returns
    a dictionary of star schema tables ready for loading into MySQL.

    Parameters:
        dataframes (dict): Raw DataFrames from extract()
                           Keys: customers, orders, order_items, order_payments,
                           order_reviews, products, sellers, geolocation,
                           category_translation

    Returns:
        dict: Star schema tables
              Keys: dim_customer, dim_product, dim_seller, dim_date,
                    dim_payment, fact_orders
    """
    print("\n" + "=" * 70)
    print("TRANSFORMATION STAGE")
    print("=" * 70)

    # ====================================================================
    # STEP 1: Clean individual tables
    # ====================================================================
    print("\n  [STEP 1] Cleaning individual tables...")

    customers = clean_customers(dataframes["customers"])
    orders = clean_orders(dataframes["orders"])
    order_items = clean_order_items(dataframes["order_items"])
    payments = clean_order_payments(dataframes["order_payments"])
    reviews = clean_order_reviews(dataframes["order_reviews"])
    products = clean_products(
        dataframes["products"],
        dataframes["category_translation"],
    )
    sellers = clean_sellers(dataframes["sellers"])
    # Geolocation is cleaned but not joined into the fact table
    _geolocation = clean_geolocation(dataframes["geolocation"])

    # ====================================================================
    # STEP 2: Join all tables into one denormalized DataFrame
    # ====================================================================
    denormalized = join_tables(
        orders, order_items, products, sellers, customers, payments, reviews
    )

    # ====================================================================
    # STEP 3: Engineer new features
    # ====================================================================
    denormalized = engineer_features(denormalized)

    # ====================================================================
    # STEP 4: Build star schema tables
    # ====================================================================
    print("\n  [STEP 4] Building star schema tables...")

    dim_customer = build_dim_customer(denormalized)
    dim_product = build_dim_product(denormalized)
    dim_seller = build_dim_seller(denormalized)
    dim_date = build_dim_date(denormalized)
    dim_payment = build_dim_payment(denormalized)

    fact_orders = build_fact_orders(
        denormalized, dim_customer, dim_product, dim_seller, dim_date, dim_payment
    )

    # ====================================================================
    # STEP 5: Final summary
    # ====================================================================
    schema = {
        "dim_customer": dim_customer,
        "dim_product": dim_product,
        "dim_seller": dim_seller,
        "dim_date": dim_date,
        "dim_payment": dim_payment,
        "fact_orders": fact_orders,
    }

    print("\n" + "=" * 70)
    print("TRANSFORMATION SUMMARY")
    print("=" * 70)
    print(f"  {'Table':<20} {'Rows':>10} {'Columns':>10}")
    print("  " + "-" * 42)
    for name, table in schema.items():
        print(f"  {name:<20} {len(table):>10,} {len(table.columns):>10}")
    print("=" * 70)

    print("[TRANSFORM] Transformation complete.\n")

    return schema


# ==============================================================================
# Allow running this script standalone for testing:
#   python -m etl.transform
#
# Requires extract.py to run first (loads CSVs).
# ==============================================================================
if __name__ == "__main__":
    from etl.extract import extract

    # Run extraction first
    raw_data = extract()

    # Run transformation
    schema = transform(raw_data)

    # Print sample rows from each table
    print("\n" + "=" * 70)
    print("SAMPLE DATA (first 3 rows per table)")
    print("=" * 70)
    for name, table in schema.items():
        print(f"\n--- {name} ---")
        print(table.head(3).to_string(index=False))
