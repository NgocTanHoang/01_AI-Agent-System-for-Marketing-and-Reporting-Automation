"""
Initialize a larger synthetic SQLite database for marketing intelligence demos.
Run directly with: python src/init_db.py
"""

from __future__ import annotations

import os
import random
import sqlite3
import math
import calendar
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
REGIONS = [
    "Đông Nam Bộ",
    "Đồng bằng sông Hồng",
    "Bắc Trung Bộ và Duyên hải miền Trung",
    "Đồng bằng sông Cửu Long",
    "Trung du và miền núi phía Bắc",
    "Tây Nguyên",
]
# Weighted by Vietnam GSO socio-economic GRDP & smartphone retail share (~65% in Đông Nam Bộ + Đồng bằng sông Hồng)
REGION_WEIGHTS = [0.36, 0.29, 0.13, 0.11, 0.06, 0.05]
PREMIUM_REGION_BIAS = {
    "Đông Nam Bộ": 1.25,
    "Đồng bằng sông Hồng": 1.18,
    "Bắc Trung Bộ và Duyên hải miền Trung": 0.92,
    "Đồng bằng sông Cửu Long": 0.85,
    "Trung du và miền núi phía Bắc": 0.80,
    "Tây Nguyên": 0.78,
}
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


def _simulate_720_days_data() -> tuple[list[tuple], list[tuple], list[tuple]]:
    # Pre-generate 50 campaigns
    campaign_list = []
    campaign_aggregates = {}
    
    all_models = [(b, m) for b, ms in BRAND_MODELS.items() for m in ms]
    model_weights = [
        5.0 if MODEL_PRICE_MAP[m] < 15_000_000 else 1.5 if MODEL_PRICE_MAP[m] <= 25_000_000 else 0.40
        for _, m in all_models
    ]

    for cid in range(1, CAMPAIGN_COUNT + 1):
        channel = random.choice(CHANNELS)
        status = random.choices(STATUSES, weights=[0.45, 0.4, 0.15], k=1)[0]
        brand, hero_model = random.choices(all_models, weights=model_weights, k=1)[0]
        campaign_name = f"{random.choice(CAMPAIGN_PREFIXES)} {brand} {random.choice(CAMPAIGN_SUFFIXES)} (ID: {cid})"
        campaign_list.append({
            "id": cid,
            "name": campaign_name,
            "channel": channel,
            "status": status,
            "brand": brand,
            "hero_model": hero_model
        })
        campaign_aggregates[campaign_name] = {"spend": 0.0, "conversions": 0, "reach": 0, "revenue": 0.0}

    start_date = datetime(2024, 7, 20)
    end_date = datetime(2026, 7, 6)
    current_date = start_date
    
    sales_rows = []
    monthly_sales = {} # (month_period, model_name) -> {"units": 0, "revenue": 0}
    sale_id_counter = 1
    
    while current_date <= end_date:
        date_str = current_date.strftime("%Y-%m-%d")
        month_period = current_date.strftime("%Y-%m")
        day_of_week = current_date.weekday()
        day = current_date.day
        month = current_date.month
        year = current_date.year
        
        # Multipliers
        # Weekends
        if day_of_week == 4:
            season_mult = 1.20
        elif day_of_week == 5:
            season_mult = 1.45
        elif day_of_week == 6:
            season_mult = 1.55
        else:
            season_mult = 0.95
            
        # Payday cycle
        if day >= 25 or day <= 5:
            salary_spend_mult = 1.15
            salary_conv_mult = 1.20
        else:
            salary_spend_mult = 1.0
            salary_conv_mult = 1.0
            
        # Q4 Ramp
        if month in (10, 11, 12):
            q4_mult = 1.10 if month == 10 else 1.18 if month == 11 else 1.25
        else:
            q4_mult = 1.0
            
        # Holidays
        holiday_mult = 1.0
        is_tet = ((month == 1 and day >= 25) or (month == 2 and day <= 5))
        is_bf = False
        if month == 11:
            c = calendar.monthcalendar(year, 11)
            fridays = [week[4] for week in c if week[4] != 0]
            if len(fridays) >= 4:
                fourth_friday = fridays[3]
                if fourth_friday - 3 <= day <= fourth_friday + 3:
                    is_bf = True
        is_11_11 = (month == 11 and 10 <= day <= 12)
        is_12_12 = (month == 12 and 11 <= day <= 13)
        
        if is_tet:
            holiday_mult = 1.60
        elif is_bf:
            holiday_mult = 1.80
        elif is_11_11:
            holiday_mult = 1.75
        elif is_12_12:
            holiday_mult = 1.70
            
        spend_mult = season_mult * salary_spend_mult * q4_mult * holiday_mult
        conv_mult = season_mult * salary_conv_mult * q4_mult * holiday_mult
        
        # Logarithmic baseline growth
        days_since_start = (current_date - start_date).days
        trend_mult = 1.0 + 0.15 * math.log(1 + days_since_start / 100.0)
        
        for c in campaign_list:
            # Lower-budget channels vs primary performance channels (~45-store mid-size chain)
            is_less_spend = (c["channel"] in ("Affiliate", "Retail Activation", "Instagram"))
            if is_less_spend:
                base_spend = random.randint(450_000, 1_100_000)
            else:
                base_spend = random.randint(1_200_000, 3_100_000)

            # Deterministic anomalies
            # 1. Google Search / YouTube CPC spike: days 200 to 205
            # 2. Always-On campaigns conversions drop: days 400 to 410
            # 3. Always-On campaign budget spike, zero impressions: days 550 to 555
            is_anomaly_1 = (200 <= days_since_start <= 205 and c["channel"] in ("Google Search", "YouTube"))
            is_anomaly_2 = (400 <= days_since_start <= 410 and "Always-On" in c["name"])
            is_anomaly_3 = (550 <= days_since_start <= 555 and "Always-On" in c["name"] and "Apple" in c["name"])

            if is_anomaly_1:
                spend = int(base_spend * spend_mult * trend_mult)
                impressions = 1000
                clicks = 1
                conversions = 0
                units_sold = 0
            elif is_anomaly_2:
                spend = int(base_spend * spend_mult * trend_mult)
                cpc = random.randint(8_000, 16_000)
                clicks = max(1, int(spend / cpc)) if cpc > 0 else 1
                impressions = clicks * random.randint(15, 30)
                conversions = 0
                units_sold = 0
            elif is_anomaly_3:
                spend = int(base_spend * 3 * spend_mult * trend_mult)
                impressions = 0
                clicks = 0
                conversions = 0
                units_sold = 0
            else:
                spend = int(base_spend * spend_mult * trend_mult)
                cpc = random.randint(8_000, 16_000)
                clicks = max(1, int(spend / cpc)) if cpc > 0 else 1
                impressions = clicks * random.randint(15, 30)

                # Realistic CVR (~0.75%-1.25%) yielding CPA ~1.0M-1.5M VND and ROAS ~10x-16x
                cvr = random.uniform(0.0075, 0.0125) * (0.85 + 0.15 * conv_mult)
                if "iPhone" in c["hero_model"]:
                    cvr *= 1.15
                raw_conv = clicks * cvr
                conversions = int(raw_conv) + (1 if random.random() < (raw_conv % 1.0) else 0)
                units_sold = conversions

            campaign_aggregates[c["name"]]["spend"] += spend
            campaign_aggregates[c["name"]]["conversions"] += conversions
            campaign_aggregates[c["name"]]["reach"] += impressions

            if units_sold > 0:
                chosen_region = random.choices(REGIONS, weights=REGION_WEIGHTS, k=1)[0]
                is_premium_model = MODEL_PRICE_MAP[c["hero_model"]] >= 24_000_000
                if is_premium_model and chosen_region not in ("Đông Nam Bộ", "Đồng bằng sông Hồng") and random.random() < 0.45:
                    chosen_region = random.choices(["Đông Nam Bộ", "Đồng bằng sông Hồng"], weights=[0.56, 0.44], k=1)[0]
                unit_price = MODEL_PRICE_MAP[c["hero_model"]]
                revenue = units_sold * unit_price
                campaign_aggregates[c["name"]]["revenue"] += revenue

                # sales tuple: (id, brand, model_name, spec_variant, units_sold, unit_price, region, customer_age_group, payment_method, launch_date, campaign_id, price_bin)
                sales_rows.append((
                    sale_id_counter,
                    c["brand"],
                    c["hero_model"],
                    random.choice(SPEC_VARIANTS),
                    units_sold,
                    unit_price,
                    chosen_region,
                    random.choices(AGE_GROUPS, weights=[0.24, 0.34, 0.22, 0.14, 0.06], k=1)[0],
                    random.choice(PAYMENTS),
                    date_str,
                    c["id"],
                    price_bin_for(unit_price)
                ))
                sale_id_counter += 1

                month_key = (month_period, c["hero_model"])
                if month_key not in monthly_sales:
                    monthly_sales[month_key] = {"units": 0, "revenue": 0.0}
                monthly_sales[month_key]["units"] += units_sold
                monthly_sales[month_key]["revenue"] += revenue

        # Organic retail sales (campaign_id = NULL, ~35-42% of total units/revenue)
        organic_batches = random.randint(4, 5)
        for _ in range(organic_batches):
            org_brand, org_model = random.choices(all_models, weights=model_weights, k=1)[0]
            org_region = random.choices(REGIONS, weights=REGION_WEIGHTS, k=1)[0]
            if MODEL_PRICE_MAP[org_model] >= 24_000_000 and org_region not in ("Đông Nam Bộ", "Đồng bằng sông Hồng") and random.random() < 0.45:
                org_region = random.choices(["Đông Nam Bộ", "Đồng bằng sông Hồng"], weights=[0.56, 0.44], k=1)[0]
            org_units = max(1, int(round(random.randint(10, 18) * (0.8 + 0.2 * conv_mult))))
            org_price = MODEL_PRICE_MAP[org_model]
            org_rev = org_units * org_price

            sales_rows.append((
                sale_id_counter,
                org_brand,
                org_model,
                random.choice(SPEC_VARIANTS),
                org_units,
                org_price,
                org_region,
                random.choices(AGE_GROUPS, weights=[0.24, 0.34, 0.22, 0.14, 0.06], k=1)[0],
                random.choice(PAYMENTS),
                date_str,
                None,
                price_bin_for(org_price)
            ))
            sale_id_counter += 1

            month_key = (month_period, org_model)
            if month_key not in monthly_sales:
                monthly_sales[month_key] = {"units": 0, "revenue": 0.0}
            monthly_sales[month_key]["units"] += org_units
            monthly_sales[month_key]["revenue"] += org_rev

        current_date += timedelta(days=1)

    # Build marketing_campaigns rows
    campaign_rows = []
    for c in campaign_list:
        agg = campaign_aggregates[c["name"]]
        roi = round(((agg["revenue"] - agg["spend"]) / agg["spend"]), 2) if agg["spend"] > 0 else 0.0
        campaign_rows.append((
            c["id"],
            c["name"],
            c["channel"],
            agg["spend"],
            agg["reach"],
            agg["conversions"],
            roi,
            c["status"],
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d")
        ))
        
    # Build sales_performance rows
    performance_rows = []
    for idx, ((month, model), vals) in enumerate(sorted(monthly_sales.items()), start=1):
        performance_rows.append((
            idx,
            model,
            vals["units"],
            vals["revenue"],
            month
        ))
        
    return campaign_rows, sales_rows, performance_rows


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
        sentiments = _build_sentiments()
        campaigns, sales, performance = _simulate_720_days_data()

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
