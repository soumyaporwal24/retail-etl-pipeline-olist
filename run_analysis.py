# ==============================================================================
# ANALYSIS ORCHESTRATOR — run_analysis.py
# ==============================================================================
# Purpose: Generate all 12 analytical charts from the star schema.
#          Connects to MySQL to read the loaded data, then runs visualize.py.
#
# Usage:
#   python run_analysis.py              # Read from MySQL (default)
#   python run_analysis.py --no-db      # Read from CSVs (no MySQL needed)
#
# The --no-db flag runs the full ETL in-memory and generates charts
# directly from DataFrames. Useful for testing without a MySQL setup.
#
# Charts are saved to: outputs/charts/
# ==============================================================================

import os
import sys
import time
from datetime import datetime


def get_project_root():
    """Returns the absolute path to the project root directory."""
    return os.path.dirname(os.path.abspath(__file__))


def run_analysis_from_mysql():
    """
    Load data from MySQL and generate all charts.
    Requires the pipeline to have been run first (tables populated).

    Connects using the same config/db_config.py as the ETL pipeline,
    so the .env file must be configured with valid MySQL credentials.
    """
    from config.db_config import get_engine
    from analysis.visualize import analyze_from_mysql

    print("=" * 60)
    print("ANALYSIS — Loading from MySQL")
    print("=" * 60)

    engine = get_engine()

    # Verify connection before proceeding
    try:
        with engine.connect() as conn:
            from sqlalchemy import text
            conn.execute(text("SELECT 1"))
        print("  ✓ MySQL connection successful")
    except Exception as e:
        print(f"\n  ✗ MySQL connection failed: {e}")
        print("\n  Options:")
        print("    1. Check your .env file (DB_HOST, DB_USER, DB_PASSWORD, DB_NAME)")
        print("    2. Make sure MySQL is running")
        print("    3. Run the pipeline first: python run_pipeline.py")
        print("    4. Use --no-db flag: python run_analysis.py --no-db")
        sys.exit(1)

    analyze_from_mysql(engine)
    engine.dispose()


def run_analysis_no_db():
    """
    Run the full ETL in-memory and generate charts without MySQL.

    This is a convenience mode for:
    - Testing chart generation without setting up MySQL
    - Quick iteration on chart styling
    - Environments where MySQL isn't available (CI/CD, demos)

    The trade-off: extraction + transformation run every time (no caching).
    """
    from etl.extract import extract
    from etl.transform import transform
    from analysis.visualize import analyze_from_dataframes

    print("=" * 60)
    print("ANALYSIS — In-Memory Mode (no MySQL)")
    print("=" * 60)
    print("  Running ETL in-memory to generate DataFrames...\n")

    # Run extraction
    raw_data = extract()

    # Run transformation
    schema_tables = transform(raw_data)

    # Generate charts from DataFrames
    analyze_from_dataframes(schema_tables)


def main():
    """
    Main entry point for the analysis script.
    Parses the --no-db flag and runs the appropriate mode.
    """
    # Add project root to Python path
    project_root = get_project_root()
    sys.path.insert(0, project_root)

    start_time = time.time()

    print(f"\nStart Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Output Dir: {os.path.join(project_root, 'outputs', 'charts')}\n")

    # Check for --no-db flag
    no_db = "--no-db" in sys.argv

    if no_db:
        run_analysis_no_db()
    else:
        run_analysis_from_mysql()

    # Print summary
    elapsed = time.time() - start_time
    print(f"\n{'=' * 60}")
    print(f"ANALYSIS COMPLETE")
    print(f"{'=' * 60}")
    print(f"  Charts saved to: {os.path.join(project_root, 'outputs', 'charts')}")
    print(f"  Total time: {elapsed:.2f} seconds")
    print(f"{'=' * 60}")


# ==============================================================================
# Entry point — run with: python run_analysis.py
# ==============================================================================
if __name__ == "__main__":
    main()
