# 🛒 Retail ETL Pipeline — Olist Brazilian E-Commerce

[![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![MySQL](https://img.shields.io/badge/MySQL-8.0+-4479A1?style=for-the-badge&logo=mysql&logoColor=white)](https://mysql.com)
[![Pandas](https://img.shields.io/badge/Pandas-2.2-150458?style=for-the-badge&logo=pandas&logoColor=white)](https://pandas.pydata.org)
[![Matplotlib](https://img.shields.io/badge/Matplotlib-3.9-11557C?style=for-the-badge&logo=python&logoColor=white)](https://matplotlib.org)

An end-to-end **Extract → Transform → Load** pipeline that ingests the [Olist Brazilian E-Commerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) dataset (9 CSV files, 100K+ orders), transforms it into a **MySQL star schema**, and generates **12 analytical visualizations** covering revenue trends, delivery performance, and customer retention.

---

## 📋 Table of Contents

- [Architecture](#-architecture)
- [Star Schema Design](#-star-schema-design)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Setup & Installation](#-setup--installation)
- [How to Run](#-how-to-run)
- [Pipeline Logging](#-pipeline-logging)
- [Analytical Charts](#-analytical-charts)
- [Key Insights](#-key-insights)
- [Data Quality Handling](#-data-quality-handling)
- [Future Improvements](#-future-improvements)
- [Author](#-author)

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                          DATA SOURCES                              │
│    9 Olist CSVs: orders, items, products, sellers, customers,      │
│    payments, reviews, geolocation, category_name_translation       │
└────────────────────────────┬────────────────────────────────────────┘
                             │
                    ┌────────▼────────┐
                    │   EXTRACTION    │  extract.py
                    │  Load 9 CSVs   │  • File validation
                    │  into Pandas   │  • Datetime parsing
                    │  DataFrames    │  • Dtype enforcement
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ TRANSFORMATION  │  transform.py
                    │  Clean & Join  │  • Null handling
                    │  Engineer      │  • Deduplication
                    │  Features      │  • Multi-table joins
                    │  Build Star    │  • Feature engineering
                    │  Schema        │  • Star schema build
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │    LOADING      │  load.py
                    │  MySQL Star    │  • DDL execution
                    │  Schema        │  • Bulk INSERT
                    │  (1 Fact +     │  • FK management
                    │   5 Dims)      │  • Row verification
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │   ANALYTICS     │  visualize.py
                    │  12 Charts     │  • Revenue trends
                    │  Saved as      │  • Delivery perf.
                    │  PNG files     │  • Customer insights
                    └─────────────────┘
```

---

## ⭐ Star Schema Design

The data warehouse uses a **Kimball-style star schema** with the fact table at the **order-item grain** (one row per product in an order).

```
                    ┌──────────────┐
                    │ dim_customer │
                    │──────────────│
                    │ customer_key │◄──┐
                    │ unique_id    │   │
                    │ city         │   │
                    │ state        │   │
                    └──────────────┘   │
                                       │
 ┌─────────────┐   ┌──────────────────────────────────────┐   ┌──────────────┐
 │ dim_product  │   │            fact_orders                │   │  dim_seller  │
 │─────────────│   │──────────────────────────────────────│   │──────────────│
 │ product_key │◄──│ order_key (PK)                        │──►│ seller_key   │
 │ product_id  │   │ customer_key (FK)                     │   │ seller_id    │
 │ category    │   │ product_key (FK)                      │   │ city         │
 │ name_len    │   │ seller_key (FK)                       │   │ state        │
 │ desc_len    │   │ date_key (FK)                         │   └──────────────┘
 │ photos_qty  │   │ payment_key (FK)                      │
 │ weight_g    │   │ order_id                              │
 │ length_cm   │   │ order_item_id                         │
 │ height_cm   │   │ price                                 │
 │ width_cm    │   │ freight_value                         │
 └─────────────┘   │ payment_value                         │
                    │ review_score                          │
 ┌─────────────┐   │ delivery_days                         │
 │  dim_date   │   │ estimated_vs_actual_days              │
 │─────────────│   │ is_late_delivery                      │
 │ date_key    │◄──│ order_status                          │
 │ full_date   │   └──────────────────────────────────────┘
 │ year        │
 │ quarter     │        ┌───────────────┐
 │ month       │        │ dim_payment   │
 │ month_name  │        │───────────────│
 │ day         │        │ payment_key   │◄── (FK from fact)
 │ day_of_week │        │ payment_type  │
 │ week_number │        │ installments  │
 │ is_weekend  │        └───────────────┘
 └─────────────┘
```

**Why this grain?** Orders can contain multiple items from different sellers/products. The order-item grain enables product-level and seller-level analysis while preserving per-item pricing and freight data.

---

## 🛠 Tech Stack

| Technology | Purpose |
|---|---|
| **Python 3.9+** | Core language for all ETL scripts |
| **Pandas 2.2** | DataFrame operations, joins, aggregations |
| **NumPy 2.1** | Numerical operations, conditional columns |
| **MySQL 8.0+** | Star schema data warehouse |
| **SQLAlchemy 2.0** | Database engine abstraction, bulk inserts |
| **PyMySQL** | MySQL driver for SQLAlchemy |
| **Matplotlib 3.9** | Chart generation (12 analytical visualizations) |
| **python-dotenv** | Environment variable management |

---

## 📂 Project Structure

```
retail-etl-pipeline-olist/
│
├── config/
│   └── db_config.py            # MySQL connection settings (reads from .env)
│
├── data/
│   └── raw/                    # Place Olist CSV files here (gitignored)
│
├── sql/
│   └── create_schema.sql       # DDL: CREATE DATABASE + 6 tables
│
├── etl/
│   ├── __init__.py
│   ├── extract.py              # Stage 1: Load CSVs → DataFrames
│   ├── transform.py            # Stage 2: Clean, join, build star schema
│   └── load.py                 # Stage 3: Insert into MySQL
│
├── analysis/
│   ├── __init__.py
│   └── visualize.py            # 12 charts with dark premium theme
│
├── outputs/
│   └── charts/                 # Generated chart PNGs (gitignored)
│
├── logs/                       # Timestamped pipeline logs (gitignored)
│
├── run_pipeline.py             # ETL orchestrator: extract → transform → load
├── run_analysis.py             # Chart generator: MySQL/in-memory → 12 PNGs
├── requirements.txt            # Python dependencies (pinned versions)
├── .env.example                # Template for MySQL credentials
├── .gitignore                  # Ignore data, outputs, logs, secrets
└── README.md                   # You are here
```

---

## 🚀 Setup & Installation

### Prerequisites

- **Python 3.9+** ([download](https://www.python.org/downloads/))
- **MySQL 8.0+** ([download](https://dev.mysql.com/downloads/mysql/))
- **Git** ([download](https://git-scm.com/downloads))

### Step 1: Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/retail-etl-pipeline-olist.git
cd retail-etl-pipeline-olist
```

### Step 2: Create a Virtual Environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Download the Dataset

1. Go to [Olist Brazilian E-Commerce Dataset on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
2. Click **Download** (requires a free Kaggle account)
3. Extract the ZIP file
4. Place all **9 CSV files** into the `data/raw/` directory:

```
data/raw/
├── olist_customers_dataset.csv
├── olist_orders_dataset.csv
├── olist_order_items_dataset.csv
├── olist_order_payments_dataset.csv
├── olist_order_reviews_dataset.csv
├── olist_products_dataset.csv
├── olist_sellers_dataset.csv
├── olist_geolocation_dataset.csv
└── product_category_name_translation.csv
```

### Step 5: Configure MySQL Credentials

```bash
# Copy the template
cp .env.example .env

# Edit .env with your MySQL credentials
# On Windows: copy .env.example .env
```

Edit `.env`:
```
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_password_here
DB_NAME=olist_retail_dw
```

> **Note:** The pipeline will automatically create the `olist_retail_dw` database and all tables. You just need a running MySQL server with valid credentials.

---

## ▶ How to Run

### Run the ETL Pipeline

```bash
python run_pipeline.py
```

This executes the full Extract → Transform → Load pipeline:
- Loads 9 CSVs into DataFrames
- Cleans, joins, and builds the star schema
- Creates the MySQL database and tables
- Inserts all data and verifies row counts
- Writes a timestamped log to `logs/`

### Generate Charts

```bash
# From MySQL (requires pipeline to be run first)
python run_analysis.py

# Without MySQL (runs ETL in-memory)
python run_analysis.py --no-db
```

Charts are saved as PNG files in `outputs/charts/`.

### Run Individual Modules (for testing)

```bash
# Test extraction only
python -m etl.extract

# Test extraction + transformation
python -m etl.transform

# Test full pipeline (extract + transform + load)
python -m etl.load

# Test chart generation
python -m analysis.visualize
```

---

## 📝 Pipeline Logging

Every pipeline run creates a timestamped log file in `logs/`:

```
logs/pipeline_20250702_143052.log
```

Log contents include:
- Pipeline start and end timestamps
- Row counts after each stage (extraction, transformation, loading)
- Per-stage execution time
- Total wall-clock runtime
- Any warnings or errors with full tracebacks

Example log output:
```
2025-07-02 14:30:52 — INFO     — RETAIL ETL PIPELINE — STARTING
2025-07-02 14:30:52 — INFO     — STAGE 1/3 — EXTRACTION
2025-07-02 14:30:54 — INFO     — Row Counts — AFTER EXTRACTION
2025-07-02 14:30:54 — INFO     —   customers                    99,441 rows
2025-07-02 14:30:54 — INFO     —   orders                       99,441 rows
2025-07-02 14:30:54 — INFO     —   order_items                 112,650 rows
2025-07-02 14:30:54 — INFO     — Extraction completed in 1.82 seconds
2025-07-02 14:31:05 — INFO     — STAGE 2/3 — TRANSFORMATION
...
2025-07-02 14:31:42 — INFO     — PIPELINE COMPLETED SUCCESSFULLY ✓
2025-07-02 14:31:42 — INFO     — Total Runtime : 49.73 seconds (0.8 min)
```

---

## 📊 Analytical Charts

12 charts across 3 categories, styled with a **dark premium theme**:

### Revenue Trends
| # | Chart | Type | Insight |
|---|---|---|---|
| 01 | Monthly Revenue Trend | Line + area fill | Identifies seasonal patterns and growth trajectory |
| 02 | Revenue by Category (Top 15) | Horizontal bar | Health & beauty, watches, and electronics lead revenue |
| 03 | Revenue by State (Top 10) | Vertical bar | SP and RJ account for ~50% of all revenue |
| 04 | Average Order Value Over Time | Line + reference | Tracks whether customers spend more over time |

### Delivery Performance
| # | Chart | Type | Insight |
|---|---|---|---|
| 05 | Delivery Time Distribution | Gradient histogram | Most deliveries cluster around 7-15 days |
| 06 | Late vs On-Time Deliveries | Donut chart | Pre-computed `is_late_delivery` flag for clean analytics |
| 07 | Avg Delivery Time by State | Bar (color-coded) | Northern states experience 2-3x longer deliveries |
| 08 | Estimated vs Actual Delivery | Scatter plot | Diagonal line separates early from late deliveries |

### Customer & Seller Insights
| # | Chart | Type | Insight |
|---|---|---|---|
| 09 | Customer Retention | Donut chart | ~3% repeat rate — typical for marketplaces |
| 10 | Top 10 Sellers | Horizontal bar | Revenue concentration among top sellers |
| 11 | Payment Type Distribution | Bar chart | Credit card dominates; boleto is #2 (unique to Brazil) |
| 12 | Review Score Distribution | Star-labeled bars | Heavily skewed toward 5 stars; 1-star correlates with late delivery |

---

## 💡 Key Insights

Based on the analysis of 100K+ orders from the Olist dataset:

1. **Revenue Growth**: The platform showed consistent month-over-month growth from 2017 to 2018, with a notable spike during Black Friday (November).

2. **São Paulo Dominance**: SP state alone accounts for ~40% of total revenue, reflecting Brazil's economic concentration.

3. **Delivery is the Pain Point**: ~8% of deliveries arrive late. Late deliveries strongly correlate with 1-star reviews, making logistics the #1 driver of customer dissatisfaction.

4. **Geographic Delivery Gap**: Customers in northern states (AM, RR, AP) wait 2-3x longer than those in SP/RJ, due to Brazil's logistics infrastructure being concentrated in the southeast.

5. **Low Retention**: Only ~3% of customers place a second order — typical for marketplace models where brand loyalty goes to the seller, not the platform.

6. **Credit Card is King**: ~74% of orders use credit cards, often in installments (parcelamento) — a distinctly Brazilian payment pattern where consumers split purchases into 2-12 monthly payments.

7. **Boleto Matters**: Bank slip (boleto) is the #2 payment method (~19%), critical for reaching Brazil's unbanked population.

8. **Review Polarity**: Reviews are bimodal — mostly 5-star or 1-star, with very few 2-4 star reviews. Customers either love it or hate it.

---

## 🧹 Data Quality Handling

The pipeline addresses these known issues in the Olist dataset:

| Issue | Table | Solution |
|---|---|---|
| ~300K duplicate rows | geolocation | Deduplicated on zip code; averaged lat/lng |
| Multiple payment rows per order | order_payments | Aggregated: summed value, kept dominant type |
| Multiple reviews per order | order_reviews | Kept latest review by answer timestamp |
| Portuguese category names | products | Joined with translation table for English |
| Null product dimensions | products | Filled with median values (robust to skew) |
| Inconsistent city name casing | customers, sellers | Standardized to Title Case |
| Missing geolocation data | customers, sellers | Filled with "Unknown" instead of dropping |
| Orders with canceled/unavailable status | orders | Filtered to valid statuses only |

---

## 🔮 Future Improvements

- [ ] Add **Apache Airflow** DAGs for scheduled pipeline runs
- [ ] Implement **Slowly Changing Dimensions** (SCD Type 2) for customer/seller updates
- [ ] Add **RFM segmentation** (Recency, Frequency, Monetary) for customer analysis
- [ ] Build an interactive **Streamlit dashboard** on top of the MySQL schema
- [ ] Add **unit tests** with pytest for each ETL stage
- [ ] Implement **incremental loading** (append new data without full reload)
- [ ] Add **data profiling** reports using ydata-profiling

---

## 👤 Author

**Your Name**
B.Tech Computer Engineering — Final Year

- GitHub: [@your_username](https://github.com/your_username)
- LinkedIn: [Your Name](https://linkedin.com/in/your_profile)
- Email: your.email@example.com

---

*Built as a portfolio project demonstrating end-to-end data engineering skills — from raw data ingestion to star schema design to analytical visualization.*
