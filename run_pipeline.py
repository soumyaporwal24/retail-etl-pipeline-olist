# ==============================================================================
# PIPELINE ORCHESTRATOR — run_pipeline.py
# ==============================================================================
# Purpose: Main entry point for the ETL pipeline.
#          Runs Extract → Transform → Load in sequence with full logging.
#
# Usage:
#   python run_pipeline.py
#
# What this script does:
#   1. Sets up dual logging (console + timestamped log file in logs/)
#   2. Runs extraction (load CSVs into DataFrames)
#   3. Runs transformation (clean, join, build star schema)
#   4. Runs loading (insert into MySQL)
#   5. Logs row counts at each stage, total runtime, and any warnings
#
# Log files are saved to: logs/pipeline_YYYYMMDD_HHMMSS.log
# ==============================================================================

import os
import sys
import time
import logging
from datetime import datetime


def get_project_root():
    """Returns the absolute path to the project root directory."""
    return os.path.dirname(os.path.abspath(__file__))


def setup_logging():
    """
    Configure dual-output logging:
    1. Console handler — prints to terminal in real-time
    2. File handler — writes to logs/pipeline_YYYYMMDD_HHMMSS.log

    Using Python's built-in logging module is a production best practice:
    - Timestamped entries for debugging
    - Severity levels (INFO, WARNING, ERROR)
    - Persisted to disk for post-run review

    Returns:
        tuple: (logger, log_filepath) — logger instance and path to the log file
    """
    # ---- Create logs directory if it doesn't exist ----
    log_dir = os.path.join(get_project_root(), "logs")
    os.makedirs(log_dir, exist_ok=True)

    # ---- Generate timestamped filename ----
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_filename = f"pipeline_{timestamp}.log"
    log_filepath = os.path.join(log_dir, log_filename)

    # ---- Configure the root logger ----
    logger = logging.getLogger("pipeline")
    logger.setLevel(logging.INFO)

    # Prevent duplicate handlers if run_pipeline is called multiple times
    if logger.hasHandlers():
        logger.handlers.clear()

    # Log format: timestamp — severity — message
    formatter = logging.Formatter(
        fmt="%(asctime)s — %(levelname)-8s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler — output to terminal
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler — persist to disk
    file_handler = logging.FileHandler(log_filepath, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger, log_filepath


def log_row_counts(logger, label, data_dict):
    """
    Log the row count of each DataFrame in a dictionary.
    Used to track data volume at each pipeline stage.

    Parameters:
        logger: Logging instance
        label (str): Stage name (e.g., "EXTRACTION", "TRANSFORMATION")
        data_dict (dict): Dictionary of {name: DataFrame}
    """
    logger.info(f"{'─' * 50}")
    logger.info(f"Row Counts — {label}")
    logger.info(f"{'─' * 50}")

    total_rows = 0
    for name, df in data_dict.items():
        row_count = len(df)
        total_rows += row_count
        logger.info(f"  {name:<25} {row_count:>10,} rows")

    logger.info(f"  {'TOTAL':<25} {total_rows:>10,} rows")
    logger.info(f"{'─' * 50}")


def run_pipeline():
    """
    Execute the full ETL pipeline: Extract → Transform → Load.

    This is the main function that orchestrates everything.
    Each stage is timed individually and logged.

    Exit codes:
        0 — Pipeline completed successfully
        1 — Pipeline failed (error details in log file)
    """
    # ---- Setup ----
    logger, log_filepath = setup_logging()

    # Add project root to Python path so imports work
    project_root = get_project_root()
    sys.path.insert(0, project_root)

    # Record pipeline start time
    pipeline_start = time.time()

    logger.info("=" * 60)
    logger.info("RETAIL ETL PIPELINE — STARTING")
    logger.info("=" * 60)
    logger.info(f"Project Root : {project_root}")
    logger.info(f"Log File     : {log_filepath}")
    logger.info(f"Start Time   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    try:
        # ==============================================================
        # STAGE 1: EXTRACTION
        # ==============================================================
        logger.info("")
        logger.info("STAGE 1/3 — EXTRACTION")
        logger.info("")

        stage_start = time.time()
        from etl.extract import extract
        raw_dataframes = extract()
        stage_time = time.time() - stage_start

        log_row_counts(logger, "AFTER EXTRACTION", raw_dataframes)
        logger.info(f"Extraction completed in {stage_time:.2f} seconds")

        # ==============================================================
        # STAGE 2: TRANSFORMATION
        # ==============================================================
        logger.info("")
        logger.info("STAGE 2/3 — TRANSFORMATION")
        logger.info("")

        stage_start = time.time()
        from etl.transform import transform
        schema_tables = transform(raw_dataframes)
        stage_time = time.time() - stage_start

        log_row_counts(logger, "AFTER TRANSFORMATION (Star Schema)", schema_tables)
        logger.info(f"Transformation completed in {stage_time:.2f} seconds")

        # ==============================================================
        # STAGE 3: LOADING
        # ==============================================================
        logger.info("")
        logger.info("STAGE 3/3 — LOADING TO MYSQL")
        logger.info("")

        stage_start = time.time()
        from etl.load import load
        load_success = load(schema_tables)
        stage_time = time.time() - stage_start

        logger.info(f"Loading completed in {stage_time:.2f} seconds")

        if not load_success:
            logger.warning("Load verification found mismatches — check row counts!")

        # ==============================================================
        # PIPELINE COMPLETE
        # ==============================================================
        total_time = time.time() - pipeline_start

        logger.info("")
        logger.info("=" * 60)
        logger.info("PIPELINE COMPLETED SUCCESSFULLY ✓")
        logger.info("=" * 60)
        logger.info(f"Total Runtime : {total_time:.2f} seconds ({total_time/60:.1f} min)")
        logger.info(f"End Time      : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Log File      : {log_filepath}")
        logger.info("=" * 60)

        return 0  # Success exit code

    except Exception as e:
        # ==============================================================
        # ERROR HANDLING
        # ==============================================================
        total_time = time.time() - pipeline_start

        logger.error("")
        logger.error("=" * 60)
        logger.error("PIPELINE FAILED ✗")
        logger.error("=" * 60)
        logger.error(f"Error: {str(e)}")
        logger.error(f"Runtime before failure: {total_time:.2f} seconds")
        logger.error(f"Log File: {log_filepath}")
        logger.error("=" * 60)

        # Log the full traceback for debugging
        import traceback
        logger.error(traceback.format_exc())

        return 1  # Failure exit code


# ==============================================================================
# Entry point — run with: python run_pipeline.py
# ==============================================================================
if __name__ == "__main__":
    exit_code = run_pipeline()
    sys.exit(exit_code)
