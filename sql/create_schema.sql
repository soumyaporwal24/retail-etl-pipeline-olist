-- ==============================================================================
-- STAR SCHEMA DDL — Olist Retail Data Warehouse
-- ==============================================================================
-- Database: olist_retail_dw
--
-- This script creates the complete star schema:
--   5 Dimension Tables + 1 Fact Table
--
-- Execution order matters: dimensions BEFORE fact (foreign key dependencies).
-- All tables use IF NOT EXISTS for idempotent re-runs.
--
-- Grain of fact_orders: ONE ROW PER ORDER-ITEM
--   An order with 3 products = 3 rows in fact_orders.
-- ==============================================================================


-- ---- Create the database if it doesn't exist ----
CREATE DATABASE IF NOT EXISTS olist_retail_dw
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE olist_retail_dw;


-- ==============================================================================
-- DIMENSION TABLES
-- ==============================================================================
-- Dimensions are loaded FIRST because the fact table references them.
-- Each dimension has a surrogate integer primary key (*_key) and a
-- natural key from the source system (*_id or *_unique_id).
-- ==============================================================================


-- ---- 1. dim_customer ----
-- Grain: One row per unique real-world customer.
-- Uses customer_unique_id (not customer_id) because Olist assigns a new
-- customer_id per order for anonymization. customer_unique_id tracks the
-- actual person across multiple orders — critical for retention analysis.
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key            INT             NOT NULL,
    customer_unique_id      VARCHAR(50)     NOT NULL,
    customer_city           VARCHAR(100)    NOT NULL DEFAULT 'Unknown',
    customer_state          CHAR(2)         NOT NULL DEFAULT 'XX',

    PRIMARY KEY (customer_key),

    -- Index on natural key for fast lookups during loading
    INDEX idx_customer_unique_id (customer_unique_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ---- 2. dim_product ----
-- Grain: One row per unique product in the catalog.
-- Category names are already translated to English (done in transform.py).
-- Physical dimensions (weight, size) enable shipping cost analysis.
CREATE TABLE IF NOT EXISTS dim_product (
    product_key                 INT             NOT NULL,
    product_id                  VARCHAR(50)     NOT NULL,
    product_category            VARCHAR(100)    NOT NULL DEFAULT 'Unknown',
    product_name_length         INT             DEFAULT 0,
    product_description_length  INT             DEFAULT 0,
    product_photos_qty          INT             DEFAULT 0,
    product_weight_g            DECIMAL(10, 2)  DEFAULT 0.00,
    product_length_cm           DECIMAL(10, 2)  DEFAULT 0.00,
    product_height_cm           DECIMAL(10, 2)  DEFAULT 0.00,
    product_width_cm            DECIMAL(10, 2)  DEFAULT 0.00,

    PRIMARY KEY (product_key),
    INDEX idx_product_id (product_id),
    INDEX idx_product_category (product_category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ---- 3. dim_seller ----
-- Grain: One row per unique seller (marketplace vendor).
-- Location data enables geographic analysis of the seller network.
CREATE TABLE IF NOT EXISTS dim_seller (
    seller_key      INT             NOT NULL,
    seller_id       VARCHAR(50)     NOT NULL,
    seller_city     VARCHAR(100)    NOT NULL DEFAULT 'Unknown',
    seller_state    CHAR(2)         NOT NULL DEFAULT 'XX',

    PRIMARY KEY (seller_key),
    INDEX idx_seller_id (seller_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ---- 4. dim_date ----
-- Grain: One row per unique calendar date in the dataset.
-- The date_key is a "smart key" formatted as YYYYMMDD integer.
--   Example: 2017-01-15 → 20170115
-- This makes date-based filtering intuitive:
--   WHERE date_key BETWEEN 20170101 AND 20171231  (all of 2017)
--
-- Pre-computed attributes (month_name, day_name, is_weekend) eliminate
-- the need for date functions in analytical queries.
CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INT             NOT NULL,
    full_date       DATE            NOT NULL,
    year            SMALLINT        NOT NULL,
    quarter         TINYINT         NOT NULL,
    month           TINYINT         NOT NULL,
    month_name      VARCHAR(15)     NOT NULL,
    day             TINYINT         NOT NULL,
    day_of_week     TINYINT         NOT NULL COMMENT '0=Monday, 6=Sunday',
    day_name        VARCHAR(10)     NOT NULL,
    week_number     TINYINT         NOT NULL,
    is_weekend      TINYINT         NOT NULL DEFAULT 0 COMMENT '1=Sat/Sun, 0=Weekday',

    PRIMARY KEY (date_key),
    INDEX idx_full_date (full_date),
    INDEX idx_year_month (year, month)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ---- 5. dim_payment ----
-- Grain: One row per unique (payment_type, installments) combination.
-- Examples: ("credit_card", 1), ("credit_card", 3), ("boleto", 1)
-- Boleto = Brazilian bank slip payment (very common in Brazil).
CREATE TABLE IF NOT EXISTS dim_payment (
    payment_key             INT             NOT NULL,
    payment_type            VARCHAR(30)     NOT NULL DEFAULT 'unknown',
    payment_installments    INT             NOT NULL DEFAULT 1,

    PRIMARY KEY (payment_key),
    INDEX idx_payment_type (payment_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ==============================================================================
-- FACT TABLE
-- ==============================================================================
-- Grain: One row per ORDER-ITEM (one product within one order).
--
-- Contains:
--   - Surrogate foreign keys → each dimension
--   - Measures: price, freight_value, payment_value, review_score
--   - Calculated metrics: delivery_days, estimated_vs_actual_days, is_late_delivery
--   - Degenerate dimensions: order_id, order_item_id, order_status
--     (kept on fact because they don't need their own dimension table)
--
-- Foreign key constraints are defined but reference checks are deferred
-- during bulk loading for performance (SET FOREIGN_KEY_CHECKS = 0).
-- ==============================================================================

CREATE TABLE IF NOT EXISTS fact_orders (
    order_key                   INT             NOT NULL,
    order_id                    VARCHAR(50)     NOT NULL,
    order_item_id               INT             NOT NULL,
    customer_key                INT             NOT NULL,
    product_key                 INT             NOT NULL,
    seller_key                  INT             NOT NULL,
    date_key                    INT             NOT NULL,
    payment_key                 INT             NOT NULL,
    price                       DECIMAL(10, 2)  NOT NULL DEFAULT 0.00,
    freight_value               DECIMAL(10, 2)  NOT NULL DEFAULT 0.00,
    payment_value               DECIMAL(10, 2)  NOT NULL DEFAULT 0.00,
    review_score                TINYINT         NOT NULL DEFAULT 0,
    delivery_days               DECIMAL(6, 1)   NOT NULL DEFAULT 0.0,
    estimated_vs_actual_days    DECIMAL(6, 1)   NOT NULL DEFAULT 0.0,
    is_late_delivery            TINYINT         NOT NULL DEFAULT 0 COMMENT '1=late, 0=on-time',
    order_status                VARCHAR(20)     NOT NULL DEFAULT 'unknown',

    PRIMARY KEY (order_key),

    -- Foreign keys to dimensions
    CONSTRAINT fk_fact_customer  FOREIGN KEY (customer_key)  REFERENCES dim_customer(customer_key),
    CONSTRAINT fk_fact_product   FOREIGN KEY (product_key)   REFERENCES dim_product(product_key),
    CONSTRAINT fk_fact_seller    FOREIGN KEY (seller_key)     REFERENCES dim_seller(seller_key),
    CONSTRAINT fk_fact_date      FOREIGN KEY (date_key)       REFERENCES dim_date(date_key),
    CONSTRAINT fk_fact_payment   FOREIGN KEY (payment_key)    REFERENCES dim_payment(payment_key),

    -- Indexes for common analytical query patterns
    INDEX idx_order_id (order_id),
    INDEX idx_order_status (order_status),
    INDEX idx_date_key (date_key),
    INDEX idx_customer_key (customer_key),
    INDEX idx_product_key (product_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
