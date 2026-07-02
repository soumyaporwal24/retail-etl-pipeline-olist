# ==============================================================================
# ANALYSIS & VISUALIZATION — visualize.py
# ==============================================================================
# Purpose: Generate 12 analytical charts from the Olist star schema,
#          covering revenue trends, delivery performance, and customer insights.
#
# This script queries the MySQL star schema (fact + dimensions) and produces
# publication-quality charts saved as PNG files in outputs/charts/.
#
# Chart Categories:
#   Revenue Trends (4 charts)        — Charts 01-04
#   Delivery Performance (4 charts)  — Charts 05-08
#   Customer & Seller Insights (4)   — Charts 09-12
#
# Each chart function:
#   1. Runs a SQL query against the star schema
#   2. Processes the results with pandas
#   3. Creates a styled matplotlib figure
#   4. Saves as PNG with tight layout
#
# Can also accept DataFrames directly (no MySQL needed) via analyze_dataframes()
# ==============================================================================

import os
import sys
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend — works without a display (servers, CI)
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker


# ==============================================================================
# GLOBAL STYLE CONFIGURATION
# ==============================================================================
# A consistent visual style across all 12 charts creates a professional,
# portfolio-ready look. These settings are applied once at module load.
# ==============================================================================

# ---- Color Palette ----
# Curated palette inspired by modern data visualization best practices.
# Primary colors for bars/lines, accent colors for highlights.
COLORS = {
    "primary":    "#4361EE",   # Royal blue — main bars and lines
    "secondary":  "#3A0CA3",   # Deep indigo — secondary elements
    "accent":     "#F72585",   # Vibrant pink — highlights and alerts
    "success":    "#06D6A0",   # Teal green — positive indicators (on-time)
    "warning":    "#FFD166",   # Warm yellow — warning indicators
    "danger":     "#EF476F",   # Coral red — negative indicators (late)
    "bg_dark":    "#1A1A2E",   # Dark navy — chart background
    "bg_card":    "#16213E",   # Slightly lighter — plot area
    "text":       "#E8E8E8",   # Light gray — all text
    "grid":       "#2A2A4A",   # Subtle purple-gray — gridlines
    "text_muted": "#8888AA",   # Muted lavender — axis labels
}

# Gradient palette for multi-bar/multi-category charts (15 colors)
GRADIENT_PALETTE = [
    "#4361EE", "#3A0CA3", "#7209B7", "#B5179E", "#F72585",
    "#06D6A0", "#118AB2", "#073B4C", "#FFD166", "#EF476F",
    "#4CC9F0", "#560BAD", "#480CA8", "#3F37C9", "#4895EF",
]

# ---- Apply global matplotlib style ----
plt.rcParams.update({
    # Figure
    "figure.facecolor":     COLORS["bg_dark"],
    "figure.edgecolor":     COLORS["bg_dark"],
    "figure.figsize":       (12, 7),
    "figure.dpi":           150,

    # Axes
    "axes.facecolor":       COLORS["bg_card"],
    "axes.edgecolor":       COLORS["grid"],
    "axes.labelcolor":      COLORS["text"],
    "axes.titlesize":       16,
    "axes.titleweight":     "bold",
    "axes.labelsize":       12,
    "axes.grid":            True,
    "axes.grid.axis":       "y",

    # Grid
    "grid.color":           COLORS["grid"],
    "grid.alpha":           0.5,
    "grid.linewidth":       0.5,

    # Ticks
    "xtick.color":          COLORS["text_muted"],
    "ytick.color":          COLORS["text_muted"],
    "xtick.labelsize":      10,
    "ytick.labelsize":      10,

    # Text
    "text.color":           COLORS["text"],

    # Legend
    "legend.facecolor":     COLORS["bg_card"],
    "legend.edgecolor":     COLORS["grid"],
    "legend.fontsize":      10,

    # Font
    "font.family":          "sans-serif",
    "font.size":            11,

    # Savefig
    "savefig.facecolor":    COLORS["bg_dark"],
    "savefig.edgecolor":    COLORS["bg_dark"],
    "savefig.bbox":         "tight",
    "savefig.pad_inches":   0.3,
})


def get_output_dir():
    """Returns the absolute path to the chart output directory."""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_dir = os.path.join(project_root, "outputs", "charts")
    os.makedirs(output_dir, exist_ok=True)
    return output_dir


def save_chart(fig, filename):
    """
    Save a matplotlib figure to outputs/charts/ and close it.
    Closing the figure frees memory — important when generating 12 charts.
    """
    filepath = os.path.join(get_output_dir(), filename)
    fig.savefig(filepath)
    plt.close(fig)
    print(f"    Saved: {filename}")


def format_currency(value):
    """Format a number as Brazilian Real currency (R$ 1,234.56)."""
    return f"R$ {value:,.2f}"


def add_value_labels(ax, bars, fmt="{:.0f}", color=None, fontsize=9):
    """
    Add value labels on top of bar chart bars.
    Makes exact values readable without needing to eyeball the y-axis.
    """
    label_color = color or COLORS["text_muted"]
    for bar in bars:
        height = bar.get_height()
        if height > 0:
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                height,
                fmt.format(height),
                ha="center", va="bottom",
                fontsize=fontsize,
                color=label_color,
                fontweight="bold",
            )


def add_value_labels_horizontal(ax, bars, fmt="{:.0f}", color=None, fontsize=9):
    """
    Add value labels at the end of horizontal bar chart bars.
    """
    label_color = color or COLORS["text_muted"]
    for bar in bars:
        width = bar.get_width()
        if width > 0:
            ax.text(
                width,
                bar.get_y() + bar.get_height() / 2.0,
                " " + fmt.format(width),
                ha="left", va="center",
                fontsize=fontsize,
                color=label_color,
                fontweight="bold",
            )


# ==============================================================================
# REVENUE TRENDS — Charts 01 to 04
# ==============================================================================


def chart_01_monthly_revenue(fact, dim_date):
    """
    Chart 01: Monthly Revenue Trend (Line Chart)

    Shows total revenue (price + freight) aggregated by month.
    Reveals seasonality, growth trends, and any anomalies.

    Query logic:
    - Join fact_orders with dim_date on date_key
    - Sum (price + freight_value) per year-month
    - Sort chronologically
    """
    # Merge fact with date dimension to get year and month
    df = fact.merge(dim_date[["date_key", "year", "month", "month_name"]], on="date_key")

    # Calculate total revenue per item (price + shipping)
    df["revenue"] = df["price"] + df["freight_value"]

    # Aggregate by year-month
    monthly = (
        df.groupby(["year", "month"], as_index=False)
        .agg(total_revenue=("revenue", "sum"))
        .sort_values(["year", "month"])
    )

    # Create a readable label like "2017-01", "2017-02", etc.
    monthly["period"] = monthly["year"].astype(str) + "-" + monthly["month"].astype(str).str.zfill(2)

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(14, 7))

    ax.plot(
        monthly["period"], monthly["total_revenue"],
        color=COLORS["primary"], linewidth=2.5, marker="o",
        markersize=5, markerfacecolor=COLORS["accent"],
        markeredgecolor=COLORS["accent"], markeredgewidth=1.5,
    )

    # Fill area under the curve for visual impact
    ax.fill_between(
        range(len(monthly)), monthly["total_revenue"],
        alpha=0.15, color=COLORS["primary"],
    )

    ax.set_title("Monthly Revenue Trend", pad=15)
    ax.set_xlabel("Month")
    ax.set_ylabel("Revenue (R$)")

    # Format y-axis as currency
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"R$ {x/1000:.0f}K"))

    # Rotate x labels to prevent overlap (many months)
    plt.xticks(rotation=45, ha="right")

    # Show only every 2nd label to reduce clutter
    for i, label in enumerate(ax.xaxis.get_ticklabels()):
        if i % 2 != 0:
            label.set_visible(False)

    save_chart(fig, "01_monthly_revenue_trend.png")


def chart_02_revenue_by_category(fact, dim_product):
    """
    Chart 02: Revenue by Product Category — Top 15 (Horizontal Bar)

    Shows which product categories generate the most revenue.
    Horizontal bars work better for long category names.
    """
    df = fact.merge(dim_product[["product_key", "product_category"]], on="product_key")
    df["revenue"] = df["price"] + df["freight_value"]

    # Top 15 categories by total revenue
    top = (
        df.groupby("product_category", as_index=False)
        .agg(total_revenue=("revenue", "sum"))
        .nlargest(15, "total_revenue")
        .sort_values("total_revenue", ascending=True)  # Ascending for horizontal bar
    )

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(12, 8))

    bars = ax.barh(
        top["product_category"], top["total_revenue"],
        color=GRADIENT_PALETTE[:15][::-1],  # Reverse to match ascending order
        edgecolor="none", height=0.7,
    )

    add_value_labels_horizontal(ax, bars, fmt="R$ {:.0f}")

    ax.set_title("Top 15 Product Categories by Revenue", pad=15)
    ax.set_xlabel("Total Revenue (R$)")
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"R$ {x/1000:.0f}K"))

    # Remove y-axis gridlines (horizontal bars have x-axis grid)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", visible=True)

    save_chart(fig, "02_revenue_by_category.png")


def chart_03_revenue_by_state(fact, dim_customer):
    """
    Chart 03: Revenue by Customer State — Top 10 (Bar Chart)

    Shows which Brazilian states have the highest spending customers.
    SP (São Paulo) and RJ (Rio de Janeiro) typically dominate.
    """
    df = fact.merge(dim_customer[["customer_key", "customer_state"]], on="customer_key")
    df["revenue"] = df["price"] + df["freight_value"]

    top = (
        df.groupby("customer_state", as_index=False)
        .agg(total_revenue=("revenue", "sum"))
        .nlargest(10, "total_revenue")
        .sort_values("total_revenue", ascending=False)
    )

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(12, 7))

    bars = ax.bar(
        top["customer_state"], top["total_revenue"],
        color=GRADIENT_PALETTE[:10],
        edgecolor="none", width=0.65,
    )

    add_value_labels(ax, bars, fmt="R$ {:.0f}", fontsize=8)

    ax.set_title("Top 10 States by Customer Revenue", pad=15)
    ax.set_xlabel("State")
    ax.set_ylabel("Total Revenue (R$)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"R$ {x/1e6:.1f}M"))

    save_chart(fig, "03_revenue_by_state.png")


def chart_04_avg_order_value(fact, dim_date):
    """
    Chart 04: Average Order Value Over Time (Line Chart)

    Tracks how the average order value (AOV) changes month over month.
    AOV = total revenue / number of unique orders in that month.
    A rising AOV means customers are spending more per transaction.
    """
    df = fact.merge(dim_date[["date_key", "year", "month"]], on="date_key")
    df["revenue"] = df["price"] + df["freight_value"]

    # Calculate AOV per month: total revenue / unique orders
    monthly = (
        df.groupby(["year", "month"], as_index=False)
        .agg(
            total_revenue=("revenue", "sum"),
            unique_orders=("order_id", "nunique"),
        )
        .sort_values(["year", "month"])
    )
    monthly["aov"] = monthly["total_revenue"] / monthly["unique_orders"]
    monthly["period"] = monthly["year"].astype(str) + "-" + monthly["month"].astype(str).str.zfill(2)

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(14, 7))

    ax.plot(
        monthly["period"], monthly["aov"],
        color=COLORS["success"], linewidth=2.5, marker="s",
        markersize=6, markerfacecolor=COLORS["warning"],
        markeredgecolor=COLORS["warning"],
    )

    # Add a horizontal reference line for overall average
    overall_aov = monthly["aov"].mean()
    ax.axhline(
        y=overall_aov, color=COLORS["accent"], linestyle="--",
        linewidth=1.5, alpha=0.7, label=f"Overall Avg: R$ {overall_aov:.2f}",
    )

    ax.set_title("Average Order Value (AOV) Over Time", pad=15)
    ax.set_xlabel("Month")
    ax.set_ylabel("Average Order Value (R$)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"R$ {x:.0f}"))
    ax.legend(loc="upper left")

    plt.xticks(rotation=45, ha="right")
    for i, label in enumerate(ax.xaxis.get_ticklabels()):
        if i % 2 != 0:
            label.set_visible(False)

    save_chart(fig, "04_avg_order_value.png")


# ==============================================================================
# DELIVERY PERFORMANCE — Charts 05 to 08
# ==============================================================================


def chart_05_delivery_time_distribution(fact):
    """
    Chart 05: Delivery Time Distribution (Histogram)

    Shows the distribution of actual delivery times (in days).
    Most deliveries cluster around 7-15 days.
    Long tails indicate logistics issues.

    Only includes delivered orders (delivery_days > 0).
    """
    # Filter to delivered orders with valid delivery times
    delivered = fact[fact["delivery_days"] > 0]["delivery_days"]

    # Cap at 60 days to avoid extreme outliers stretching the chart
    delivered = delivered[delivered <= 60]

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(12, 7))

    n, bins, patches = ax.hist(
        delivered, bins=40, color=COLORS["primary"],
        edgecolor=COLORS["bg_dark"], alpha=0.85, linewidth=0.5,
    )

    # Color the bars on a gradient: green (fast) → red (slow)
    # This creates an intuitive "fast = good, slow = bad" visual
    bin_centers = 0.5 * (bins[:-1] + bins[1:])
    norm = plt.Normalize(bin_centers.min(), bin_centers.max())
    for patch, center in zip(patches, bin_centers):
        # Interpolate between success (green) and danger (red)
        ratio = norm(center)
        r = int(6 + ratio * (239 - 6))       # 06 → EF
        g = int(214 - ratio * (214 - 71))     # D6 → 47
        b = int(160 - ratio * (160 - 111))    # A0 → 6F
        patch.set_facecolor(f"#{r:02x}{g:02x}{b:02x}")

    # Add median line
    median_days = delivered.median()
    ax.axvline(
        x=median_days, color=COLORS["warning"], linestyle="--",
        linewidth=2, label=f"Median: {median_days:.1f} days",
    )

    ax.set_title("Delivery Time Distribution", pad=15)
    ax.set_xlabel("Delivery Time (Days)")
    ax.set_ylabel("Number of Orders")
    ax.legend(loc="upper right", fontsize=12)

    save_chart(fig, "05_delivery_time_distribution.png")


def chart_06_late_vs_ontime(fact):
    """
    Chart 06: Late vs On-Time Deliveries (Pie Chart)

    Uses the pre-computed is_late_delivery column from the fact table.
    This is a simple GROUP BY — no date arithmetic at viz time.

    Only includes delivered orders (delivery_days > 0).
    """
    # Filter to delivered orders only
    delivered = fact[fact["delivery_days"] > 0]

    # Count late vs on-time using pre-computed flag
    counts = delivered["is_late_delivery"].value_counts()
    on_time = counts.get(0, 0)
    late = counts.get(1, 0)

    labels = ["On-Time / Early", "Late Delivery"]
    sizes = [on_time, late]
    colors = [COLORS["success"], COLORS["danger"]]
    explode = (0.03, 0.06)  # Slightly explode the "late" slice for emphasis

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(9, 9))

    wedges, texts, autotexts = ax.pie(
        sizes, labels=labels, autopct="%1.1f%%",
        colors=colors, explode=explode,
        startangle=90, pctdistance=0.55,
        wedgeprops={"edgecolor": COLORS["bg_dark"], "linewidth": 2},
        textprops={"fontsize": 14, "fontweight": "bold"},
    )

    # Style the percentage text
    for autotext in autotexts:
        autotext.set_fontsize(16)
        autotext.set_fontweight("bold")
        autotext.set_color(COLORS["bg_dark"])

    # Add a center circle to make it a donut chart (more modern look)
    centre_circle = plt.Circle((0, 0), 0.35, fc=COLORS["bg_card"], ec=COLORS["grid"])
    ax.add_artist(centre_circle)

    # Add total count in the center
    total = on_time + late
    ax.text(0, 0.05, f"{total:,}", ha="center", va="center",
            fontsize=22, fontweight="bold", color=COLORS["text"])
    ax.text(0, -0.1, "deliveries", ha="center", va="center",
            fontsize=12, color=COLORS["text_muted"])

    ax.set_title("Late vs On-Time Deliveries", pad=20, fontsize=18)

    save_chart(fig, "06_late_vs_ontime.png")


def chart_07_avg_delivery_by_state(fact, dim_customer):
    """
    Chart 07: Average Delivery Time by State (Bar Chart)

    Shows which states experience the longest/shortest delivery times.
    States far from São Paulo (where most sellers are) tend to have longer times.
    Only includes delivered orders.
    """
    df = fact[fact["delivery_days"] > 0].merge(
        dim_customer[["customer_key", "customer_state"]], on="customer_key"
    )

    # Average delivery days per state, top 15
    state_avg = (
        df.groupby("customer_state", as_index=False)
        .agg(
            avg_delivery=("delivery_days", "mean"),
            order_count=("order_id", "count"),
        )
    )

    # Filter to states with at least 100 orders (avoid noisy small samples)
    state_avg = (
        state_avg[state_avg["order_count"] >= 100]
        .nlargest(15, "avg_delivery")
        .sort_values("avg_delivery", ascending=False)
    )

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(12, 7))

    # Color bars: green for fast, red for slow
    max_days = state_avg["avg_delivery"].max()
    min_days = state_avg["avg_delivery"].min()
    bar_colors = []
    for val in state_avg["avg_delivery"]:
        ratio = (val - min_days) / (max_days - min_days) if max_days > min_days else 0
        r = int(6 + ratio * (239 - 6))
        g = int(214 - ratio * (214 - 71))
        b = int(160 - ratio * (160 - 111))
        bar_colors.append(f"#{r:02x}{g:02x}{b:02x}")

    bars = ax.bar(
        state_avg["customer_state"], state_avg["avg_delivery"],
        color=bar_colors, edgecolor="none", width=0.65,
    )

    add_value_labels(ax, bars, fmt="{:.1f}d", fontsize=9)

    ax.set_title("Average Delivery Time by State (Top 15)", pad=15)
    ax.set_xlabel("Customer State")
    ax.set_ylabel("Average Delivery Time (Days)")

    save_chart(fig, "07_avg_delivery_by_state.png")


def chart_08_estimated_vs_actual(fact):
    """
    Chart 08: Estimated vs Actual Delivery (Scatter Plot)

    Each dot is a delivered order.
    X-axis = estimated delivery days, Y-axis = actual delivery days.
    Points above the diagonal line = late deliveries.
    Points below = early deliveries.

    Uses a random sample for performance (100K+ points would be too dense).
    """
    delivered = fact[
        (fact["delivery_days"] > 0) & (fact["estimated_vs_actual_days"].notna())
    ].copy()

    # Calculate estimated days for the x-axis
    # estimated_vs_actual = estimated - actual
    # So estimated = actual + estimated_vs_actual
    delivered["estimated_days"] = delivered["delivery_days"] + delivered["estimated_vs_actual_days"]

    # Filter out unreasonable values
    delivered = delivered[
        (delivered["delivery_days"] <= 60) & (delivered["estimated_days"] <= 60) &
        (delivered["delivery_days"] > 0) & (delivered["estimated_days"] > 0)
    ]

    # Sample for performance (max 5000 points)
    if len(delivered) > 5000:
        delivered = delivered.sample(n=5000, random_state=42)

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(10, 10))

    # Color by late/on-time
    colors = delivered["is_late_delivery"].map({
        0: COLORS["success"],
        1: COLORS["danger"],
    })

    ax.scatter(
        delivered["estimated_days"], delivered["delivery_days"],
        c=colors, alpha=0.4, s=15, edgecolors="none",
    )

    # Diagonal reference line (estimated = actual)
    max_val = max(delivered["estimated_days"].max(), delivered["delivery_days"].max())
    ax.plot([0, max_val], [0, max_val], color=COLORS["warning"],
            linestyle="--", linewidth=2, alpha=0.8, label="Perfect Estimate")

    ax.set_title("Estimated vs Actual Delivery Time", pad=15)
    ax.set_xlabel("Estimated Delivery (Days)")
    ax.set_ylabel("Actual Delivery (Days)")
    ax.legend(loc="upper left", fontsize=12)
    ax.grid(axis="both", visible=True)

    # Add quadrant labels
    ax.text(max_val * 0.7, max_val * 0.3, "EARLY", fontsize=14, alpha=0.4,
            color=COLORS["success"], fontweight="bold", ha="center")
    ax.text(max_val * 0.3, max_val * 0.7, "LATE", fontsize=14, alpha=0.4,
            color=COLORS["danger"], fontweight="bold", ha="center")

    save_chart(fig, "08_estimated_vs_actual.png")


# ==============================================================================
# CUSTOMER & SELLER INSIGHTS — Charts 09 to 12
# ==============================================================================


def chart_09_customer_retention(fact, dim_customer):
    """
    Chart 09: Customer Retention — Repeat vs One-Time Buyers (Donut Chart)

    Counts how many customers placed only 1 order vs 2+ orders.
    Uses customer_unique_id (via customer_key → dim_customer) for accurate
    person-level counting (not the per-order customer_id).

    Low repeat rate (~3%) is typical for marketplaces like Olist.
    """
    df = fact.merge(
        dim_customer[["customer_key", "customer_unique_id"]], on="customer_key"
    )

    # Count unique orders per real customer
    orders_per_customer = (
        df.groupby("customer_unique_id", as_index=False)
        .agg(order_count=("order_id", "nunique"))
    )

    one_time = (orders_per_customer["order_count"] == 1).sum()
    repeat = (orders_per_customer["order_count"] > 1).sum()

    labels = ["One-Time Buyers", "Repeat Buyers"]
    sizes = [one_time, repeat]
    colors = [COLORS["primary"], COLORS["accent"]]
    explode = (0.02, 0.08)

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(9, 9))

    wedges, texts, autotexts = ax.pie(
        sizes, labels=labels, autopct="%1.1f%%",
        colors=colors, explode=explode,
        startangle=90, pctdistance=0.6,
        wedgeprops={"edgecolor": COLORS["bg_dark"], "linewidth": 2},
        textprops={"fontsize": 14, "fontweight": "bold"},
    )

    for autotext in autotexts:
        autotext.set_fontsize(16)
        autotext.set_fontweight("bold")
        autotext.set_color(COLORS["text"])

    # Donut center
    centre_circle = plt.Circle((0, 0), 0.35, fc=COLORS["bg_card"], ec=COLORS["grid"])
    ax.add_artist(centre_circle)

    total = one_time + repeat
    retention_rate = (repeat / total * 100) if total > 0 else 0
    ax.text(0, 0.05, f"{retention_rate:.1f}%", ha="center", va="center",
            fontsize=24, fontweight="bold", color=COLORS["accent"])
    ax.text(0, -0.1, "retention", ha="center", va="center",
            fontsize=12, color=COLORS["text_muted"])

    ax.set_title("Customer Retention: Repeat vs One-Time", pad=20, fontsize=18)

    save_chart(fig, "09_customer_retention.png")


def chart_10_top_sellers(fact, dim_seller):
    """
    Chart 10: Top 10 Sellers by Revenue (Horizontal Bar)

    Identifies the highest-grossing sellers on the marketplace.
    Seller IDs are anonymized, so we use short labels.
    """
    df = fact.merge(dim_seller[["seller_key", "seller_id", "seller_city"]], on="seller_key")
    df["revenue"] = df["price"] + df["freight_value"]

    top = (
        df.groupby(["seller_id", "seller_city"], as_index=False)
        .agg(total_revenue=("revenue", "sum"))
        .nlargest(10, "total_revenue")
        .sort_values("total_revenue", ascending=True)
    )

    # Create short labels: first 8 chars of seller_id + city
    top["label"] = top["seller_id"].str[:8] + "... (" + top["seller_city"] + ")"

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(12, 8))

    bars = ax.barh(
        top["label"], top["total_revenue"],
        color=GRADIENT_PALETTE[:10][::-1],
        edgecolor="none", height=0.65,
    )

    add_value_labels_horizontal(ax, bars, fmt="R$ {:.0f}")

    ax.set_title("Top 10 Sellers by Revenue", pad=15)
    ax.set_xlabel("Total Revenue (R$)")
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"R$ {x/1000:.0f}K"))
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", visible=True)

    save_chart(fig, "10_top_sellers.png")


def chart_11_payment_distribution(fact, dim_payment):
    """
    Chart 11: Payment Type Distribution (Bar Chart)

    Shows the breakdown of payment methods used by customers.
    Brazil has unique payment methods:
    - credit_card: Most common
    - boleto: Bank slip — very popular in Brazil for unbanked consumers
    - voucher: Gift cards / promotional credits
    - debit_card: Less common
    """
    df = fact.merge(dim_payment[["payment_key", "payment_type"]], on="payment_key")

    # Count orders per payment type
    payment_counts = (
        df.groupby("payment_type", as_index=False)
        .agg(order_count=("order_id", "nunique"))
        .sort_values("order_count", ascending=False)
    )

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(10, 7))

    bar_colors = [COLORS["primary"], COLORS["secondary"], COLORS["accent"],
                  COLORS["success"], COLORS["warning"]]

    bars = ax.bar(
        payment_counts["payment_type"],
        payment_counts["order_count"],
        color=bar_colors[:len(payment_counts)],
        edgecolor="none", width=0.55,
    )

    add_value_labels(ax, bars, fmt="{:,.0f}")

    ax.set_title("Payment Type Distribution", pad=15)
    ax.set_xlabel("Payment Method")
    ax.set_ylabel("Number of Orders")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"{x/1000:.0f}K"))

    save_chart(fig, "11_payment_distribution.png")


def chart_12_review_scores(fact):
    """
    Chart 12: Review Score Distribution (Bar Chart)

    Shows the distribution of customer review scores (1-5 stars).
    Olist data is heavily skewed toward 5-star reviews.
    Low scores (1-2) often correlate with late deliveries.

    Excludes score 0 (no review submitted).
    """
    # Filter out score 0 (no review)
    reviews = fact[fact["review_score"] > 0]["review_score"].value_counts().sort_index()

    # Map scores to colors: 1-2 = red, 3 = yellow, 4-5 = green
    score_colors = {
        1: COLORS["danger"],
        2: COLORS["accent"],
        3: COLORS["warning"],
        4: COLORS["primary"],
        5: COLORS["success"],
    }
    colors = [score_colors.get(score, COLORS["primary"]) for score in reviews.index]

    # Star labels
    labels = [f"{'★' * score}" for score in reviews.index]

    # ---- Plot ----
    fig, ax = plt.subplots(figsize=(10, 7))

    bars = ax.bar(
        labels, reviews.values,
        color=colors, edgecolor="none", width=0.55,
    )

    add_value_labels(ax, bars, fmt="{:,.0f}")

    ax.set_title("Customer Review Score Distribution", pad=15)
    ax.set_xlabel("Review Score")
    ax.set_ylabel("Number of Reviews")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"{x/1000:.0f}K"))

    save_chart(fig, "12_review_scores.png")


# ==============================================================================
# MAIN ANALYSIS FUNCTIONS
# ==============================================================================


def analyze_from_mysql(engine):
    """
    Load star schema tables from MySQL and generate all charts.
    Used by run_analysis.py when MySQL is available.

    Parameters:
        engine: SQLAlchemy engine connected to olist_retail_dw
    """
    print("\n  [ANALYZE] Loading data from MySQL...")

    # Load all star schema tables into DataFrames
    tables = {}
    table_names = [
        "fact_orders", "dim_customer", "dim_product",
        "dim_seller", "dim_date", "dim_payment",
    ]

    for name in table_names:
        tables[name] = pd.read_sql(f"SELECT * FROM {name}", con=engine)
        print(f"    Loaded {name}: {len(tables[name]):,} rows")

    # Generate all charts
    generate_all_charts(tables)


def analyze_from_dataframes(schema_tables):
    """
    Generate all charts directly from DataFrames (no MySQL needed).
    Used for testing transforms without a database connection.

    Parameters:
        schema_tables (dict): Star schema DataFrames from transform()
    """
    print("\n  [ANALYZE] Using in-memory DataFrames...")
    generate_all_charts(schema_tables)


def generate_all_charts(tables):
    """
    Generate all 12 charts from the star schema tables.

    Parameters:
        tables (dict): Must contain keys: fact_orders, dim_customer,
                       dim_product, dim_seller, dim_date, dim_payment
    """
    fact = tables["fact_orders"]
    dim_customer = tables["dim_customer"]
    dim_product = tables["dim_product"]
    dim_seller = tables["dim_seller"]
    dim_date = tables["dim_date"]
    dim_payment = tables["dim_payment"]

    print("\n" + "=" * 70)
    print("GENERATING CHARTS")
    print("=" * 70)
    print(f"  Output directory: {get_output_dir()}\n")

    # ---- Revenue Trends ----
    print("  📊 Revenue Trends:")
    chart_01_monthly_revenue(fact, dim_date)
    chart_02_revenue_by_category(fact, dim_product)
    chart_03_revenue_by_state(fact, dim_customer)
    chart_04_avg_order_value(fact, dim_date)

    # ---- Delivery Performance ----
    print("\n  🚚 Delivery Performance:")
    chart_05_delivery_time_distribution(fact)
    chart_06_late_vs_ontime(fact)
    chart_07_avg_delivery_by_state(fact, dim_customer)
    chart_08_estimated_vs_actual(fact)

    # ---- Customer & Seller Insights ----
    print("\n  👥 Customer & Seller Insights:")
    chart_09_customer_retention(fact, dim_customer)
    chart_10_top_sellers(fact, dim_seller)
    chart_11_payment_distribution(fact, dim_payment)
    chart_12_review_scores(fact)

    print(f"\n  ✓ All 12 charts saved to: {get_output_dir()}")
    print("=" * 70)


# ==============================================================================
# Allow running this script standalone for testing:
#   python -m analysis.visualize
#
# When run standalone, it attempts to connect to MySQL.
# If MySQL is unavailable, it runs the full ETL in-memory.
# ==============================================================================
if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    try:
        from config.db_config import get_engine
        engine = get_engine()
        # Test the connection
        with engine.connect() as conn:
            conn.execute(pd.io.sql.text("SELECT 1"))
        print("[ANALYZE] Connected to MySQL — loading from database.")
        analyze_from_mysql(engine)
        engine.dispose()
    except Exception as e:
        print(f"[ANALYZE] MySQL not available ({e})")
        print("[ANALYZE] Falling back to in-memory ETL...")
        from etl.extract import extract
        from etl.transform import transform
        raw = extract()
        schema = transform(raw)
        analyze_from_dataframes(schema)
