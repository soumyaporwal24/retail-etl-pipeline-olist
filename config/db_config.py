# ==============================================================================
# Database Configuration
# ==============================================================================
# Reads MySQL connection parameters from environment variables.
# Falls back to a .env file in the project root via python-dotenv.
# This keeps credentials out of source code — a production best practice.
# ==============================================================================

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine

# ---- Load .env file (if it exists) into environment variables ----
# The .env file should be in the project root (one level above config/)
load_dotenv()


def get_db_config():
    """
    Returns a dictionary of MySQL connection parameters.
    All values come from environment variables with sensible defaults
    for local development.
    """
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", 3306)),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "olist_retail_dw"),
    }


def get_engine():
    """
    Creates and returns a SQLAlchemy engine connected to the MySQL database.
    Uses PyMySQL as the driver (pure Python, no C dependencies).

    The engine is the core interface for all database operations:
    - load.py uses it to bulk-insert DataFrames via pandas' to_sql()
    - run_analysis.py uses it to query the star schema for visualizations

    Connection string format: mysql+pymysql://user:password@host:port/database
    """
    config = get_db_config()

    # Build the connection URL
    connection_url = (
        f"mysql+pymysql://{config['user']}:{config['password']}"
        f"@{config['host']}:{config['port']}/{config['database']}"
    )

    # echo=False suppresses SQL query logging (set True for debugging)
    engine = create_engine(connection_url, echo=False)

    return engine


def get_raw_connection():
    """
    Returns a raw mysql-connector-python connection.
    Used for executing DDL scripts (CREATE TABLE, etc.) where
    SQLAlchemy's ORM abstraction isn't needed.
    """
    import mysql.connector

    config = get_db_config()

    connection = mysql.connector.connect(
        host=config["host"],
        port=config["port"],
        user=config["user"],
        password=config["password"],
        # Note: database may not exist yet when creating schema,
        # so we connect without specifying it and use CREATE DATABASE IF NOT EXISTS
    )

    return connection
