# ==============================================================================
# LOADING LAYER — load.py
# ==============================================================================
# Purpose: Load the star schema DataFrames into MySQL tables.
#
# This is the third and final stage of the ETL pipeline:
#   Extract → Transform → LOAD (you are here)
#
# What this script does:
#   1. Connects to MySQL using config/db_config.py
#   2. Creates the database and tables by executing sql/create_schema.sql
#   3. Truncates existing data (for idempotent re-runs)
#   4. Bulk inserts dimension tables first, then the fact table
#   5. Verifies row counts match between DataFrames and MySQL tables
#
# Loading order matters:
#   Dimensions BEFORE fact (foreign key constraints).
#   Truncation is done in REVERSE order: fact BEFORE dimensions.
#
# Performance notes:
#   - Foreign key checks are disabled during bulk loading (SET FOREIGN_KEY_CHECKS=0)
#   - pandas to_sql() with method='multi' batches INSERT statements
#   - chunksize limits memory usage for large tables
# ==============================================================================

import os
import sys
import pandas as pd
from sqlalchemy import text


def get_project_root():
    """
    Resolves the absolute path to the project root directory.
    Works regardless of where the script is called from.
    """
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def execute_schema_sql(engine, db_name):
    """
    Reads and executes the sql/create_schema.sql file to create the
    database and all star schema tables.

    The SQL file contains:
    - CREATE DATABASE IF NOT EXISTS
    - USE database
    - CREATE TABLE IF NOT EXISTS (x6)

    We split the file on semicolons and execute each statement separately
    because SQLAlchemy's execute() doesn't support multi-statement strings.

    Parameters:
        engine: SQLAlchemy engine (connected WITHOUT a specific database)
        db_name (str): Name of the database to create/use
    """
    sql_path = os.path.join(get_project_root(), "sql", "create_schema.sql")

    if not os.path.exists(sql_path):
        print(f"[ERROR] Schema file not found: {sql_path}")
        sys.exit(1)

    print(f"\n  [SCHEMA] Executing: {sql_path}")

    # Read the entire SQL file
    with open(sql_path, "r", encoding="utf-8") as f:
        sql_content = f.read()

    # Split on semicolons to get individual statements
    # Filter out empty/whitespace-only statements
    statements = [s.strip() for s in sql_content.split(";") if s.strip()]

    # Execute each statement
    with engine.connect() as conn:
        for stmt in statements:
            # Skip pure comments (lines starting with --)
            if all(line.strip().startswith("--") or not line.strip()
                   for line in stmt.split("\n")):
                continue
            try:
                conn.execute(text(stmt))
            except Exception as e:
                print(f"    WARNING: Statement failed: {str(e)[:100]}")
        conn.commit()

    print(f"  [SCHEMA] Database '{db_name}' and all tables created successfully.")


def truncate_tables(engine):
    """
    Truncates all star schema tables in the correct order for a clean reload.

    Order: fact table FIRST, then dimensions.
    This respects foreign key constraints (can't truncate a dimension
    that's still referenced by the fact table).

    We disable foreign key checks temporarily for a clean TRUNCATE.
    """
    # Truncation order: fact first, then dimensions (reverse of load order)
    tables = [
        "fact_orders",
        "dim_customer",
        "dim_product",
        "dim_seller",
        "dim_date",
        "dim_payment",
    ]

    print("\n  [TRUNCATE] Clearing existing data for idempotent reload...")

    with engine.connect() as conn:
        # Disable FK checks — allows TRUNCATE without constraint errors
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))

        for table in tables:
            try:
                conn.execute(text(f"TRUNCATE TABLE {table}"))
                print(f"    Truncated: {table}")
            except Exception as e:
                # Table might not exist on first run — that's OK
                print(f"    Skipped {table} (may not exist yet): {str(e)[:80]}")

        # Re-enable FK checks
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.commit()


def load_table(engine, df, table_name, chunksize=5000):
    """
    Loads a single DataFrame into a MySQL table using pandas to_sql().

    Parameters:
        engine: SQLAlchemy engine (connected to the target database)
        df (pd.DataFrame): Data to load
        table_name (str): Target MySQL table name
        chunksize (int): Number of rows per INSERT batch
                         5000 is a good balance of speed vs memory

    How it works:
    - if_exists='append': Inserts into existing table (already created by DDL)
    - method='multi': Combines multiple rows into a single INSERT statement
      e.g., INSERT INTO t (a, b) VALUES (1, 2), (3, 4), (5, 6)
      This is MUCH faster than individual INSERT per row
    - index=False: Don't write the DataFrame index as a column
    """
    rows = len(df)
    print(f"    Loading {table_name}: {rows:,} rows...", end=" ", flush=True)

    try:
        df.to_sql(
            name=table_name,
            con=engine,
            if_exists="append",   # Table already exists from DDL
            index=False,          # Don't write DataFrame index
            method="multi",       # Batch INSERT for speed
            chunksize=chunksize,  # Rows per batch
        )
        print("✓")
    except Exception as e:
        print(f"✗ ERROR: {e}")
        raise


def verify_load(engine, schema_tables):
    """
    Verifies that the number of rows in MySQL matches the DataFrames.
    This is a critical post-load validation step.

    Prints a comparison table and flags any mismatches.
    Returns True if all counts match, False otherwise.
    """
    print("\n" + "=" * 70)
    print("LOAD VERIFICATION")
    print("=" * 70)
    print(f"  {'Table':<20} {'DataFrame':>12} {'MySQL':>12} {'Match':>8}")
    print("  " + "-" * 54)

    all_match = True

    with engine.connect() as conn:
        for table_name, df in schema_tables.items():
            df_count = len(df)

            try:
                result = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
                mysql_count = result.scalar()
            except Exception:
                mysql_count = "ERROR"

            if isinstance(mysql_count, int) and mysql_count == df_count:
                status = "✓"
            else:
                status = "✗ MISMATCH"
                all_match = False

            print(f"  {table_name:<20} {df_count:>12,} {str(mysql_count):>12} {status:>8}")

    print("  " + "-" * 54)
    if all_match:
        print("  All tables verified: row counts match. ✓")
    else:
        print("  WARNING: Some tables have mismatched row counts!")
    print("=" * 70)

    return all_match


def load(schema_tables):
    """
    Main loading function — the public API of this module.

    Orchestrates the complete loading process:
    1. Create a SQLAlchemy engine (without database — for CREATE DATABASE)
    2. Execute DDL to create database and tables
    3. Create a new engine pointing to the target database
    4. Truncate existing data
    5. Disable foreign key checks for bulk loading speed
    6. Load dimensions first, then fact table
    7. Re-enable foreign key checks
    8. Verify row counts

    Parameters:
        schema_tables (dict): Star schema DataFrames from transform()
                              Keys: dim_customer, dim_product, dim_seller,
                              dim_date, dim_payment, fact_orders

    Returns:
        bool: True if all tables loaded and verified successfully
    """
    # Import here to avoid circular imports at module level
    sys.path.insert(0, get_project_root())
    from config.db_config import get_db_config, get_engine

    config = get_db_config()
    db_name = config["database"]

    print("\n" + "=" * 70)
    print("LOADING STAGE")
    print("=" * 70)
    print(f"  Target database: {db_name}")
    print(f"  Host: {config['host']}:{config['port']}")

    # ====================================================================
    # STEP 1: Create database and tables
    # ====================================================================
    # First, get an engine WITHOUT specifying a database
    # (the database may not exist yet)
    from sqlalchemy import create_engine
    server_url = (
        f"mysql+pymysql://{config['user']}:{config['password']}"
        f"@{config['host']}:{config['port']}/"
    )
    server_engine = create_engine(server_url, echo=False)

    execute_schema_sql(server_engine, db_name)
    server_engine.dispose()  # Close the server-level connection

    # ====================================================================
    # STEP 2: Connect to the target database
    # ====================================================================
    engine = get_engine()

    # ====================================================================
    # STEP 3: Truncate existing data (idempotent reload)
    # ====================================================================
    truncate_tables(engine)

    # ====================================================================
    # STEP 4: Load data — dimensions first, then fact
    # ====================================================================
    print("\n  [LOAD] Inserting data into MySQL...")

    # Disable FK checks for faster bulk loading
    # Without this, MySQL validates every FK on every INSERT — very slow
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        conn.commit()

    # Load order: dimensions before fact
    load_order = [
        "dim_customer",
        "dim_product",
        "dim_seller",
        "dim_date",
        "dim_payment",
        "fact_orders",  # Last — depends on all dimensions
    ]

    for table_name in load_order:
        if table_name in schema_tables:
            load_table(engine, schema_tables[table_name], table_name)
        else:
            print(f"    WARNING: {table_name} not found in schema_tables — skipping")

    # Re-enable FK checks after loading
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.commit()

    # ====================================================================
    # STEP 5: Verify row counts
    # ====================================================================
    success = verify_load(engine, schema_tables)

    # Clean up
    engine.dispose()

    print("[LOAD] Loading complete.\n")

    return success


# ==============================================================================
# Allow running this script standalone for testing:
#   python -m etl.load
#
# Requires extract.py and transform.py to run first.
# ==============================================================================
if __name__ == "__main__":
    from etl.extract import extract
    from etl.transform import transform

    # Run the full pipeline
    raw_data = extract()
    schema_tables = transform(raw_data)
    success = load(schema_tables)

    if success:
        print("\n✓ Pipeline completed successfully!")
    else:
        print("\n✗ Pipeline completed with verification errors.")
        sys.exit(1)
