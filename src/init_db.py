"""
Initialize a larger synthetic SQLite database for marketing intelligence demos.
Run directly with: python src/init_db.py
"""

from __future__ import annotations

import os
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta

from faker import Faker


DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "raw", "marketing_intelligence.db")

fake = Faker("en_US")
random.seed(42)
Faker.seed(42)

BRAND_MODELS: dict[str, list[str]] = {
    "Apple": ["iPhone 17 Pro", "iPhone 17", "iPhone 16"],
    "Samsung": ["Galaxy S26 Ultra", "Galaxy A56", "Galaxy Z Fold 7"],
    "Xiaomi": ["Mi 16 Pro", "Redmi Note 14", "POCO F7"],
    "Google": ["Pixel 10 Pro", "Pixel 10"],
    "Oppo": ["Find X9 Pro", "Reno 13"],
    "Vivo": ["X200 Ultra", "V50 Pro"],
    "Nothing": ["Phone 4 Pro", "Phone 3a"],
}

MODEL_PRICE_MAP = {
    "iPhone 17 Pro": 32_000_000,
    "iPhone 17": 24_000_000,
    "iPhone 16": 19_000_000,
    "Galaxy S26 Ultra": 30_000_000,
    "Galaxy A56": 11_500_000,
    "Galaxy Z Fold 7": 41_000_000,
    "Mi 16 Pro": 19_000_000,
    "Redmi Note 14": 7_200_000,
    "POCO F7": 13_500_000,
    "Pixel 10 Pro": 28_000_000,
    "Pixel 10": 21_000_000,
    "Find X9 Pro": 26_000_000,
    "Reno 13": 12_800_000,
    "X200 Ultra": 24_000_000,
    "V50 Pro": 14_200_000,
    "Phone 4 Pro": 18_500_000,
    "Phone 3a": 10_900_000,
}

CHANNELS = [
    "TikTok",
    "Facebook",
    "Google Search",
    "YouTube",
    "Instagram",
    "KOL Partnership",
    "Affiliate",
    "Retail Activation",
]
PLATFORMS = ["TikTok", "Facebook", "Instagram", "YouTube", "X", "Threads"]
STATUSES = ["Completed", "Active", "Planned"]
REGIONS = ["North", "South", "Central", "Highlands", "Mekong Delta"]
AGE_GROUPS = ["18-24", "25-34", "35-44", "45-54", "55+"]
PAYMENTS = ["Credit Card", "E-Wallet", "Cash", "Installment", "Bank Transfer"]
EMOTIONS = ["Happy", "Excited", "Relieved", "Skeptical", "Frustrated", "Curious"]
COMPLAINTS = [
    "Price too high",
    "Battery drains quickly",
    "Camera app is slow",
    "Device gets warm during gaming",
    "Charging adapter not included",
    "Limited stock availability",
    "Screen brightness under sunlight",
    "Notification sync inconsistency",
]
HOT_KEYWORDS = [
    "AI camera",
    "mobile photography",
    "battery endurance",
    "gaming flagship",
    "creator phone",
    "foldable phone",
    "TikTok live shopping",
    "mobile video stabilization",
    "trade-in offer",
    "student installment",
]
CAMPAIGN_PREFIXES = [
    "Always-On",
    "Hero Launch",
    "Flash Sale",
    "Creator Push",
    "Mega Deal",
    "Festival Sprint",
    "AI Showcase",
    "Video Commerce",
]
CAMPAIGN_SUFFIXES = [
    "Growth Wave",
    "Prime Conversion",
    "Momentum Burst",
    "Demand Booster",
    "Reach Engine",
    "Launch Lift",
    "Conversion Reset",
]
SPEC_VARIANTS = ["128GB/8GB", "256GB/8GB", "256GB/12GB", "512GB/12GB"]

CAMPAIGN_COUNT = 50
SALES_COUNT = 7_500
SENTIMENT_COUNT = 1_000


def price_bin_for(price: int) -> str:
    if price < 8_000_000:
        return "Duoi 8 trieu"
    if price < 15_000_000:
        return "8-15 trieu"
    if price < 25_000_000:
        return "15-25 trieu"
    return "Tren 25 trieu"


def _build_competitors() -> list[tuple]:
    return [
        (1, "Apple", "iPhone 17 Pro", "AI 2.0, A19, ProRes", "Flagship", 32_000_000, 2025, "Ecosystem", "Slow charging"),
        (2, "Samsung", "Galaxy S26 Ultra", "100x Zoom, S-Pen, AI Edit", "Flagship", 30_000_000, 2026, "Display", "Bulky form factor"),
        (3, "Xiaomi", "Mi 16 Pro", "120W Charge, Leica camera", "High", 19_000_000, 2026, "Charging speed", "Occasional UI bugs"),
        (4, "Oppo", "Find X9 Pro", "Hasselblad camera tuning", "Flagship", 26_000_000, 2026, "Portrait photography", "Limited availability"),
        (5, "Google", "Pixel 10 Pro", "Tensor G5, native AI suite", "Flagship", 28_000_000, 2025, "Software intelligence", "Weak hardware perception"),
        (6, "Vivo", "X200 Ultra", "Zeiss optics, gimbal video", "Flagship", 24_000_000, 2026, "Video quality", "Lower brand awareness"),
        (7, "Nothing", "Phone 4 Pro", "Distinct industrial design", "Premium Mid", 18_500_000, 2026, "Brand identity", "Smaller retail footprint"),
        (8, "Sony", "Xperia 1 VII", "4K creator display", "Niche", 35_000_000, 2026, "Screen fidelity", "High price"),
    ]


def _build_campaigns() -> list[tuple]:
    rows: list[tuple] = []
    today = datetime.now()

    for campaign_id in range(1, CAMPAIGN_COUNT + 1):
        channel = random.choice(CHANNELS)
        status = random.choices(STATUSES, weights=[0.45, 0.4, 0.15], k=1)[0]
        brand = random.choice(list(BRAND_MODELS.keys()))
        hero_model = random.choice(BRAND_MODELS[brand])
        budget = random.randint(60, 450) * 1_000_000
        reach = random.randint(220_000, 9_000_000)
        conversion_rate = random.uniform(0.003, 0.028)
        conversions = int(reach * conversion_rate)
        avg_order_value = MODEL_PRICE_MAP[hero_model] * random.uniform(0.92, 1.18)
        attributed_revenue = conversions * avg_order_value * random.uniform(0.18, 0.34)
        roi = round(max(0.15, (attributed_revenue - budget) / budget), 2)
        start_date = (today - timedelta(days=random.randint(20, 240))).strftime("%Y-%m-%d")
        end_date = (today + timedelta(days=random.randint(0, 90))).strftime("%Y-%m-%d")
        campaign_name = f"{random.choice(CAMPAIGN_PREFIXES)} {brand} {random.choice(CAMPAIGN_SUFFIXES)}"

        rows.append(
            (
                campaign_id,
                campaign_name,
                channel,
                budget,
                reach,
                conversions,
                roi,
                status,
                start_date,
                end_date,
            )
        )

    return rows


def _build_sales(campaign_count: int) -> list[tuple]:
    rows: list[tuple] = []
    model_launch_dates: dict[str, str] = {}

    for brand, models in BRAND_MODELS.items():
        for model in models:
            launch_offset = random.randint(30, 360)
            model_launch_dates[model] = (datetime.now() - timedelta(days=launch_offset)).strftime("%Y-%m-%d")

    for sale_id in range(1, SALES_COUNT + 1):
        brand = random.choice(list(BRAND_MODELS.keys()))
        model = random.choice(BRAND_MODELS[brand])
        unit_price = MODEL_PRICE_MAP[model]
        units_sold = random.randint(1, 4)
        campaign_id = random.choice([None] + list(range(1, campaign_count + 1)))

        rows.append(
            (
                sale_id,
                brand,
                model,
                random.choice(SPEC_VARIANTS),
                units_sold,
                unit_price,
                random.choice(REGIONS),
                random.choices(AGE_GROUPS, weights=[0.24, 0.34, 0.22, 0.14, 0.06], k=1)[0],
                random.choice(PAYMENTS),
                model_launch_dates[model],
                campaign_id,
                price_bin_for(unit_price),
            )
        )

    return rows


def _build_sentiments() -> list[tuple]:
    rows: list[tuple] = []

    for sentiment_id in range(1, SENTIMENT_COUNT + 1):
        keyword = random.choice(HOT_KEYWORDS + [fake.catch_phrase().lower()])
        positive_score = round(random.uniform(0.25, 0.94), 2)
        negative_buffer = random.uniform(0.02, 0.28)
        negative_score = round(max(0.01, min(0.72, 1 - positive_score - negative_buffer)), 2)
        total_mentions = random.randint(200, 120_000)

        rows.append(
            (
                sentiment_id,
                keyword,
                positive_score,
                negative_score,
                total_mentions,
                random.choice(COMPLAINTS),
                random.choice(PLATFORMS),
                random.choice(EMOTIONS),
            )
        )

    return rows


def _build_performance(sales_rows: list[tuple]) -> list[tuple]:
    monthly: dict[tuple[str, str], dict[str, int | float]] = defaultdict(lambda: {"units_sold": 0, "revenue": 0.0})

    for row in sales_rows:
        _, _, model_name, _, units_sold, unit_price, _, _, _, launch_date, _, _ = row
        launch_dt = datetime.strptime(launch_date, "%Y-%m-%d")
        for _ in range(random.randint(1, 3)):
            sale_month = (launch_dt + timedelta(days=random.randint(15, 180))).strftime("%Y-%m")
            monthly[(model_name, sale_month)]["units_sold"] += units_sold
            monthly[(model_name, sale_month)]["revenue"] += units_sold * unit_price

    performance_rows: list[tuple] = []
    for idx, ((model_name, month_period), values) in enumerate(sorted(monthly.items()), start=1):
        performance_rows.append(
            (
                idx,
                model_name,
                int(values["units_sold"]),
                float(values["revenue"]),
                month_period,
            )
        )

    return performance_rows


def init_db(db_path: str = DB_PATH) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

    if os.path.exists(db_path):
        os.remove(db_path)
        print(f"Removed existing database: {db_path}")

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=OFF;")
        cursor.execute("PRAGMA synchronous=OFF;")
        cursor.execute("PRAGMA temp_store=MEMORY;")
        cursor.execute("PRAGMA cache_size=-20000;")

        cursor.execute(
            """
            CREATE TABLE competitor_products (
                id            INTEGER PRIMARY KEY,
                brand         TEXT,
                model_name    TEXT,
                key_features  TEXT,
                price_segment TEXT,
                current_price REAL,
                release_year  INTEGER,
                strengths     TEXT,
                weaknesses    TEXT
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE marketing_campaigns (
                id            INTEGER PRIMARY KEY,
                campaign_name TEXT,
                channel       TEXT,
                budget        REAL,
                reach         INTEGER,
                conversions   INTEGER,
                roi           REAL,
                status        TEXT,
                start_date    DATE,
                end_date      DATE
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE social_sentiment (
                id                 INTEGER PRIMARY KEY,
                keyword            TEXT,
                positive_score     REAL,
                negative_score     REAL,
                total_mentions     INTEGER,
                top_complaint      TEXT,
                trending_platform  TEXT,
                top_emotion        TEXT
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE sales (
                id                 INTEGER PRIMARY KEY,
                brand              TEXT,
                model_name         TEXT,
                spec_variant       TEXT,
                units_sold         INTEGER,
                unit_price         REAL,
                region             TEXT,
                customer_age_group TEXT,
                payment_method     TEXT,
                launch_date        DATE,
                campaign_id        INTEGER,
                price_bin          TEXT,
                FOREIGN KEY (campaign_id) REFERENCES marketing_campaigns(id)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE sales_performance (
                id           INTEGER PRIMARY KEY,
                model_name   TEXT,
                units_sold   INTEGER,
                revenue      REAL,
                month_period TEXT
            )
            """
        )

        competitors = _build_competitors()
        campaigns = _build_campaigns()
        sales = _build_sales(len(campaigns))
        sentiments = _build_sentiments()
        performance = _build_performance(sales)

        cursor.executemany("INSERT INTO competitor_products VALUES (?,?,?,?,?,?,?,?,?)", competitors)
        cursor.executemany("INSERT INTO marketing_campaigns VALUES (?,?,?,?,?,?,?,?,?,?)", campaigns)
        cursor.executemany("INSERT INTO social_sentiment VALUES (?,?,?,?,?,?,?,?)", sentiments)
        cursor.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", sales)
        cursor.executemany("INSERT INTO sales_performance VALUES (?,?,?,?,?)", performance)

        cursor.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_sales_campaign_id ON sales(campaign_id);
            CREATE INDEX IF NOT EXISTS idx_sales_model_region ON sales(model_name, region);
            CREATE INDEX IF NOT EXISTS idx_sales_launch_date ON sales(launch_date);
            CREATE INDEX IF NOT EXISTS idx_campaigns_channel_roi ON marketing_campaigns(channel, roi DESC);
            CREATE INDEX IF NOT EXISTS idx_campaigns_date_range ON marketing_campaigns(start_date, end_date);
            CREATE INDEX IF NOT EXISTS idx_sales_performance_month_model ON sales_performance(month_period, model_name);
            CREATE INDEX IF NOT EXISTS idx_sentiment_keyword_mentions ON social_sentiment(keyword, total_mentions DESC);
            CREATE INDEX IF NOT EXISTS idx_competitor_model_price ON competitor_products(model_name, current_price);
            """
        )

        conn.commit()

    print(
        f"Database initialized at: {os.path.abspath(db_path)}\n"
        f"  - competitor_products : {len(competitors)} records\n"
        f"  - marketing_campaigns : {len(campaigns)} records\n"
        f"  - social_sentiment    : {len(sentiments)} records\n"
        f"  - sales               : {len(sales)} records\n"
        f"  - sales_performance   : {len(performance)} records"
    )


if __name__ == "__main__":
    init_db()
