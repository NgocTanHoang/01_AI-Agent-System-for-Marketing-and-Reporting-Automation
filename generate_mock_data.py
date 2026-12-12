#!/usr/bin/env python3
"""
generate_mock_data.py
Seeding script for testing Analytics & Reporting.
Creates a mock SQLite database (mock_marketing.db) containing:
1. User-requested tables: products, campaigns, daily_performance
2. System-required tables: sales, marketing_campaigns, social_sentiment, sales_performance, competitor_products
Also generates mock vector text files.
"""

import os
import sqlite3
import random
import math
import calendar
from datetime import datetime, timedelta

DB_FILE = "mock_marketing.db"
VECTOR_DIR = os.path.join("data", "raw", "marketing_content")

# Products specifications for Di Dong Viet (prices in VND)
PRODUCTS = [
    {"name": "iPhone 15 Pro Max", "category": "Smartphones", "cost": 27000000, "sale": 34990000, "depth": 150},
    {"name": "Samsung Galaxy S24 Ultra", "category": "Smartphones", "cost": 24000000, "sale": 31990000, "depth": 120},
    {"name": "Oppo Find N3", "category": "Smartphones", "cost": 30000000, "sale": 41990000, "depth": 40},
    {"name": "Xiaomi 14 Ultra", "category": "Smartphones", "cost": 22000000, "sale": 29990000, "depth": 80},
    {"name": "MacBook Air M3", "category": "Laptops", "cost": 21000000, "sale": 27990000, "depth": 60},
    {"name": "Asus ROG Zephyrus G14", "category": "Laptops", "cost": 32000000, "sale": 42990000, "depth": 30},
    {"name": "Ultra Thin Clear Case", "category": "Accessories", "cost": 150000, "sale": 290000, "depth": 500},
    {"name": "Premium Glass Screen Protector", "category": "Accessories", "cost": 100000, "sale": 190000, "depth": 600},
    {"name": "Legacy Fast Charger 18W", "category": "Accessories", "cost": 250000, "sale": 150000, "depth": 1000},  # Deficit SKU
]

# Campaigns specifications
CAMPAIGNS = [
    {"name": "TikTok Tech Review Series", "channel": "TikTok", "status": "Active", "budget": 150000000},
    {"name": "TikTok Mega Sale Sprint", "channel": "TikTok", "status": "Completed", "budget": 450000000},
    {"name": "Meta Flagship Launch Burst", "channel": "Meta", "status": "Completed", "budget": 600000000},
    {"name": "Meta Retargeting Hub", "channel": "Meta", "status": "Active", "budget": 200000000},
    {"name": "Google Premium Search Domination", "channel": "Google", "status": "Active", "budget": 350000000},
    {"name": "Google Shopping Auto Feed", "channel": "Google", "status": "Active", "budget": 250000000},
    {"name": "CRM Loyalty Upgrade Offer", "channel": "CRM", "status": "Completed", "budget": 80000000},
    {"name": "CRM Birthday Automation", "channel": "CRM", "status": "Active", "budget": 50000000},
]

def init_db():
    if os.path.exists(DB_FILE):
        os.remove(DB_FILE)

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    # --- 1. User-requested tables ---
    cursor.execute("""
        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            category TEXT CHECK(category IN ('Smartphones', 'Laptops', 'Accessories')),
            cost_price_vnd INTEGER NOT NULL,
            sale_price_vnd INTEGER NOT NULL,
            inventory_depth INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE campaigns (
            campaign_id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_name TEXT NOT NULL,
            channel TEXT CHECK(channel IN ('TikTok', 'Meta', 'Google', 'CRM')),
            status TEXT CHECK(status IN ('Active', 'Completed')),
            allocated_budget_vnd INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE daily_performance (
            log_date DATE NOT NULL,
            campaign_id INTEGER,
            product_id INTEGER,
            spend_vnd INTEGER NOT NULL,
            impressions INTEGER NOT NULL,
            clicks INTEGER NOT NULL,
            conversions INTEGER NOT NULL,
            revenue_vnd INTEGER NOT NULL,
            units_sold INTEGER NOT NULL,
            PRIMARY KEY (log_date, campaign_id, product_id),
            FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        )
    """)

    # --- 2. System-required tables ---
    cursor.execute("""
        CREATE TABLE sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand TEXT,
            model_name TEXT,
            spec_variant TEXT,
            units_sold INTEGER,
            unit_price REAL,
            region TEXT,
            customer_age_group TEXT,
            payment_method TEXT,
            launch_date TEXT,
            campaign_id INTEGER,
            price_bin TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE marketing_campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_name TEXT,
            channel TEXT,
            budget REAL,
            reach INTEGER,
            conversions INTEGER,
            roi REAL,
            status TEXT,
            start_date TEXT,
            end_date TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE sales_performance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            model_name TEXT,
            units_sold INTEGER,
            revenue REAL,
            month_period TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE competitor_products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand TEXT,
            model_name TEXT,
            key_features TEXT,
            price_segment TEXT,
            current_price REAL,
            release_year INTEGER,
            strengths TEXT,
            weaknesses TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE social_sentiment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT,
            positive_score REAL,
            negative_score REAL,
            total_mentions INTEGER,
            top_complaint TEXT,
            trending_platform TEXT,
            top_emotion TEXT
        )
    """)

    conn.commit()
    print("Database tables initialized successfully.")
    return conn

def seed_static_tables(conn):
    cursor = conn.cursor()
    
    # 1. User products & campaigns
    for p in PRODUCTS:
        cursor.execute("""
            INSERT INTO products (product_name, category, cost_price_vnd, sale_price_vnd, inventory_depth)
            VALUES (?, ?, ?, ?, ?)
        """, (p["name"], p["category"], p["cost"], p["sale"], p["depth"]))
        
    for c in CAMPAIGNS:
        cursor.execute("""
            INSERT INTO campaigns (campaign_name, channel, status, allocated_budget_vnd)
            VALUES (?, ?, ?, ?)
        """, (c["name"], c["channel"], c["status"], c["budget"]))

    # 2. System competitor products
    competitors = [
        ("Apple", "iPhone 15 Pro Max", "A17 Pro chip, Titanium build", "Premium", 34990000, 2023, "Excellent camera, high status", "Expensive, slow charging"),
        ("Samsung", "Galaxy S24 Ultra", "S-Pen, AI Zoom", "Premium", 31990000, 2024, "Excellent display, versatility", "Large size, heavy"),
        ("Xiaomi", "Xiaomi 14 Ultra", "Leica optics, Snapdragon 8 Gen 3", "Premium", 29990000, 2024, "Superior camera sensors", "UI bloatware"),
    ]
    for brand, model, features, seg, price, yr, strg, weak in competitors:
        cursor.execute("""
            INSERT INTO competitor_products (brand, model_name, key_features, price_segment, current_price, release_year, strengths, weaknesses)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (brand, model, features, seg, price, yr, strg, weak))

    # 3. System social sentiment
    sentiments = [
        ("iPhone 15 Pro Max", 0.85, 0.15, 1200, "High trade-in price", "TikTok", "Joy"),
        ("Samsung Galaxy S24 Ultra", 0.80, 0.20, 950, "Great AI translator", "Facebook", "Surprise"),
        ("Legacy Fast Charger 18W", 0.20, 0.80, 450, "Charging too slow", "Youtube", "Sadness"),
    ]
    for kw, pos, neg, tot, complaint, platform, emotion in sentiments:
        cursor.execute("""
            INSERT INTO social_sentiment (keyword, positive_score, negative_score, total_mentions, top_complaint, trending_platform, top_emotion)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (kw, pos, neg, tot, complaint, platform, emotion))

    conn.commit()
    print("Reference tables populated.")

def generate_performance_data(conn):
    cursor = conn.cursor()
    
    # Fetch lists from DB
    cursor.execute("SELECT product_id, product_name, sale_price_vnd, cost_price_vnd, category FROM products")
    products_db = {row[1]: {"id": row[0], "sale": row[2], "cost": row[3], "category": row[4]} for row in cursor.fetchall()}
    
    cursor.execute("SELECT campaign_id, campaign_name, channel FROM campaigns")
    campaigns_db = {row[1]: {"id": row[0], "channel": row[2]} for row in cursor.fetchall()}

    end_date = datetime.now()
    start_date = end_date - timedelta(days=720) # Expanded to 720 days
    
    current_date = start_date
    
    # Dictionary to aggregate monthly data for sales_performance
    monthly_sales = {} # key: (month_period, model_name) -> {"units": 0, "revenue": 0}
    
    # Lists to aggregate campaign totals for marketing_campaigns
    campaign_aggregates = {c_name: {"spend": 0, "conversions": 0, "reach": 0} for c_name in campaigns_db}

    print("Generating performance and sales records over 720 days...")
    
    while current_date <= end_date:
        date_str = current_date.strftime("%Y-%m-%d")
        month_period = current_date.strftime("%Y-%m")
        day_of_week = current_date.weekday()
        day = current_date.day
        month = current_date.month
        year = current_date.year
        
        # 1. Seasonality multiplier (weekends have higher traffic)
        if day_of_week == 4:
            season_mult = 1.20
        elif day_of_week == 5:
            season_mult = 1.45
        elif day_of_week == 6:
            season_mult = 1.55
        else:
            season_mult = 0.95
            
        # 2. Monthly Salary Cycle (days 25 to 5)
        if day >= 25 or day <= 5:
            salary_spend_mult = 1.15
            salary_conv_mult = 1.20
        else:
            salary_spend_mult = 1.0
            salary_conv_mult = 1.0

        # 3. Q4 Ramp
        if month == 10:
            q4_mult = 1.10
        elif month == 11:
            q4_mult = 1.18
        elif month == 12:
            q4_mult = 1.25
        else:
            q4_mult = 1.0

        # 4. Holiday Surges
        holiday_mult = 1.0
        # Tet: Jan 25 to Feb 5
        is_tet = ((month == 1 and day >= 25) or (month == 2 and day <= 5))
        # Black Friday: 4th Friday of Nov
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

        # Overall logarithmic baseline growth trend
        days_since_start = (current_date - start_date).days
        trend_mult = 1.0 + 0.15 * math.log(1 + days_since_start / 100.0)

        for c_name, c_info in campaigns_db.items():
            is_crm = (c_info["channel"] == "CRM")
            
            target_products = list(products_db.keys())

            for p_name in target_products:
                p_info = products_db[p_name]
                
                # Base spend calculation
                if is_crm:
                    base_spend = random.randint(150000, 500000)
                else:
                    base_spend = random.randint(1500000, 5000000)
                    
                # Anomaly Checks
                is_anomaly_1 = (200 <= days_since_start <= 205 and c_info["channel"] == "Google")
                is_anomaly_2 = (400 <= days_since_start <= 410 and c_name == "TikTok Tech Review Series")
                is_anomaly_3 = (550 <= days_since_start <= 555 and c_name == "Meta Flagship Launch Burst")

                if is_anomaly_1:
                    # Anomaly 1: Google campaigns CPC spike x4, CTR collapses, 0 conversions
                    spend = int(base_spend * spend_mult * trend_mult)
                    impressions = 1000
                    clicks = 1
                    conversions = 0
                    units_sold = 0
                    revenue = 0
                elif is_anomaly_2:
                    # Anomaly 2: TikTok Tech Review Series landing page conversion drop to 0%
                    spend = int(base_spend * spend_mult * trend_mult)
                    cpc = random.randint(1500, 3500)
                    clicks = max(1, int(spend / cpc)) if cpc > 0 else 1
                    impressions = clicks * random.randint(15, 30)
                    conversions = 0
                    units_sold = 0
                    revenue = 0
                elif is_anomaly_3:
                    # Anomaly 3: Meta budget spike x3, zero impressions/clicks/conversions
                    spend = int(base_spend * 3 * spend_mult * trend_mult)
                    impressions = 0
                    clicks = 0
                    conversions = 0
                    units_sold = 0
                    revenue = 0
                else:
                    spend = int(base_spend * spend_mult * trend_mult)
                    cpc = random.randint(1500, 3500)
                    clicks = max(1, int(spend / cpc)) if cpc > 0 else 1
                    impressions = clicks * random.randint(15, 30)
                    
                    cvr = random.uniform(0.015, 0.04) * conv_mult
                    if p_name == "iPhone 15 Pro Max":
                        cvr *= 1.5
                    elif p_name == "Legacy Fast Charger 18W":
                        cvr *= 0.3
                        
                    conversions = int(clicks * cvr)
                    units_sold = conversions
                    revenue = units_sold * p_info["sale"]

                # 1. Populate daily_performance (user table)
                cursor.execute("""
                    INSERT INTO daily_performance (
                        log_date, campaign_id, product_id, spend_vnd, impressions, clicks, conversions, revenue_vnd, units_sold
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (date_str, c_info["id"], p_info["id"], spend, impressions, clicks, conversions, revenue, units_sold))

                # 2. Populate sales (system table)
                if units_sold > 0:
                    cursor.execute("""
                        INSERT INTO sales (brand, model_name, spec_variant, units_sold, unit_price, region, customer_age_group, payment_method, launch_date, campaign_id, price_bin)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        "Apple" if "iPhone" in p_name or "MacBook" in p_name else "Samsung" if "Galaxy" in p_name else "Other",
                        p_name,
                        "Standard",
                        units_sold,
                        p_info["sale"],
                        random.choice(["Mien Nam", "Mien Bac", "Mien Trung"]),
                        random.choice(["18-24", "25-34", "35-44"]),
                        random.choice(["Tien mat", "Chuyen khoan", "Tra gop"]),
                        (start_date + timedelta(days=random.randint(0, max(1, days_since_start)))).strftime("%Y-%m-%d"),
                        c_info["id"],
                        "High" if p_info["sale"] > 20000000 else "Mid" if p_info["sale"] > 5000000 else "Low"
                    ))

                # Aggregate monthly data
                month_key = (month_period, p_name)
                if month_key not in monthly_sales:
                    monthly_sales[month_key] = {"units": 0, "revenue": 0}
                monthly_sales[month_key]["units"] += units_sold
                monthly_sales[month_key]["revenue"] += revenue

                # Aggregate campaign data
                campaign_aggregates[c_name]["spend"] += spend
                campaign_aggregates[c_name]["conversions"] += conversions
                campaign_aggregates[c_name]["reach"] += impressions # use impressions as reach approximation

        current_date += timedelta(days=1)

    # 3. Populate sales_performance (system table)
    for (m_period, model), vals in monthly_sales.items():
        cursor.execute("""
            INSERT INTO sales_performance (model_name, units_sold, revenue, month_period)
            VALUES (?, ?, ?, ?)
        """, (model, vals["units"], vals["revenue"], m_period))

    # 4. Populate marketing_campaigns (system table)
    for c_name, c_temp in zip(CAMPAIGNS, CAMPAIGNS):
        agg = campaign_aggregates[c_name["name"]]
        roi = round(((agg["conversions"] * 500000) / agg["spend"]) * 100, 2) if agg["spend"] > 0 else 0
        cursor.execute("""
            INSERT INTO marketing_campaigns (campaign_name, channel, budget, reach, conversions, roi, status, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            c_name["name"],
            c_name["channel"],
            agg["spend"],
            agg["reach"],
            agg["conversions"],
            roi,
            c_name["status"],
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d")
        ))

    conn.commit()
    print("Performance and sales tables generated.")

def generate_vector_context_files():
    os.makedirs(VECTOR_DIR, exist_ok=True)
    
    brand_playbook = """DI DONG VIET BRAND PLAYBOOK
Core Identity: Didongviet.vn is Vietnam's premium tech retail chain, positioning itself as a customer-centric retail partner ("Chuyen giao gia tri vuot troi").
Target Audience: Premium buyers seeking genuine products (Chinh hang), tech-enthusiasts, Gen Z creators, and family upgrade segments.
Tone of Voice: Trustworthy, professional, yet energetic and customer-first. Avoid overly technical jargon without explaining local benefits.
Key Product Focus areas: iPhone flagships, Samsung Galaxy foldables, high-performance laptops.
TikTok Content Strategy: Emphasize trade-in values ("Thu cu doi moi"), showing instant cash savings and 0% installment benefits.
"""

    campaign_guideline = """CAMPAIGN STRATEGY & METRIC BENCHMARKS
Attribution Rules: Direct-click conversion attribution on Meta and Google. 3-day view attribution for short-form video formats on TikTok.
KPI Benchmarks:
- Standard CPA upper bound target for Accessories: 25,000 VND.
- Standard CPA upper bound target for Smartphones: 300,000 VND.
- Overall target ROAS: > 15x for smartphone campaigns; > 3x for accessories.
Critical Warning: TikTok campaigns must lead directly to a validated checkout funnel. Broken checkout paths violate the brand guidelines and lead to budget wastage.
"""

    with open(os.path.join(VECTOR_DIR, "mock_brand_playbook.txt"), "w", encoding="utf-8") as f:
        f.write(brand_playbook)
    with open(os.path.join(VECTOR_DIR, "mock_campaign_guideline.txt"), "w", encoding="utf-8") as f:
        f.write(campaign_guideline)
        
    print(f"Mock vector context files written to {VECTOR_DIR}")

def main():
    conn = init_db()
    try:
        seed_static_tables(conn)
        generate_performance_data(conn)
        generate_vector_context_files()
        print("Mock data generation successfully completed.")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
