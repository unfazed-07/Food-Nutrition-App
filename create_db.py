import json
import os
import sqlite3
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_FILE = os.path.join(BASE_DIR, "INDB.xlsx")
DB_FILE = os.path.join(BASE_DIR, "nutrition.db")


def safe_float(val, default=0.0):
    try:
        v = float(val)
        return default if pd.isna(v) else v
    except (TypeError, ValueError):
        return default


def extract_micros(row, prefix=""):
    return {
        "fibre_g": round(safe_float(row.get(f"{prefix}fibre_g")), 2),
        "sugar_g": round(safe_float(row.get(f"{prefix}freesugar_g")), 2),
        "sat_fat_g": round(safe_float(row.get(f"{prefix}sfa_mg")) / 1000.0, 2),
        "cholesterol_mg": round(safe_float(row.get(f"{prefix}cholesterol_mg")), 2),
        "calcium_mg": round(safe_float(row.get(f"{prefix}calcium_mg")), 2),
        "iron_mg": round(safe_float(row.get(f"{prefix}iron_mg")), 2),
        "potassium_mg": round(safe_float(row.get(f"{prefix}potassium_mg")), 2),
        "sodium_mg": round(safe_float(row.get(f"{prefix}sodium_mg")), 2),
        "vit_a_ug": round(safe_float(row.get(f"{prefix}vita_ug")), 2),
        "vit_c_mg": round(safe_float(row.get(f"{prefix}vitc_mg")), 2),
        "vit_d_ug": round(
            safe_float(row.get(f"{prefix}vitd2_ug")) + safe_float(row.get(f"{prefix}vitd3_ug")), 2
        ),
    }


def create_database():
    if not os.path.exists(EXCEL_FILE):
        raise FileNotFoundError(f"Could not find '{EXCEL_FILE}'. Place INDB.xlsx in the same folder.")

    df = pd.read_excel(EXCEL_FILE, sheet_name="Nutrient Data")

    records = []
    for _, r in df.iterrows():
        code = str(r["food_code"]).strip()
        name = str(r["food_name"]).strip()

        kcal = round(safe_float(r.get("energy_kcal")), 2)
        pro = round(safe_float(r.get("protein_g")), 2)
        carb = round(safe_float(r.get("carb_g")), 2)
        fat = round(safe_float(r.get("fat_g")), 2)
        fibre = round(safe_float(r.get("fibre_g")), 2)
        calcium = round(safe_float(r.get("calcium_mg")), 2)
        iron = round(safe_float(r.get("iron_mg")), 2)

        raw_unit = r.get("servings_unit")
        serv_unit = "100g" if pd.isna(raw_unit) or not str(raw_unit).strip() else str(raw_unit).strip()

        u_kcal = round(safe_float(r.get("unit_serving_energy_kcal"), kcal), 2)
        u_pro = round(safe_float(r.get("unit_serving_protein_g"), pro), 2)
        u_carb = round(safe_float(r.get("unit_serving_carb_g"), carb), 2)
        u_fat = round(safe_float(r.get("unit_serving_fat_g"), fat), 2)
        u_fibre = round(safe_float(r.get("unit_serving_fibre_g"), fibre), 2)

        g100_m = extract_micros(r, "")
        serv_m = extract_micros(r, "unit_serving_")
        if sum(serv_m.values()) == 0:
            serv_m = g100_m

        records.append((
            code, name, kcal, pro, carb, fat, fibre, calcium, iron,
            serv_unit, u_kcal, u_pro, u_carb, u_fat, u_fibre,
            "indb", json.dumps({"g100": g100_m, "serv": serv_m}),
        ))

    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    cur.executescript("""
        DROP TABLE IF EXISTS water_logs;
        DROP TABLE IF EXISTS meal_logs;
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS foods;

        CREATE TABLE foods (
            food_code TEXT PRIMARY KEY,
            food_name TEXT NOT NULL,
            energy_kcal REAL NOT NULL,
            protein_g REAL NOT NULL,
            carb_g REAL NOT NULL,
            fat_g REAL NOT NULL,
            fibre_g REAL NOT NULL,
            calcium_mg REAL NOT NULL,
            iron_mg REAL NOT NULL,
            servings_unit TEXT,
            unit_serving_kcal REAL,
            unit_serving_protein_g REAL,
            unit_serving_carb_g REAL,
            unit_serving_fat_g REAL,
            unit_serving_fibre_g REAL,
            source TEXT NOT NULL DEFAULT 'indb',
            shared_micros_json TEXT
        );

        CREATE INDEX idx_foods_name ON foods(food_name);
        CREATE INDEX idx_foods_source ON foods(source);

        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            daily_calorie_goal REAL NOT NULL DEFAULT 2000,
            daily_protein_goal REAL NOT NULL DEFAULT 100,
            height_cm REAL,
            weight_kg REAL,
            age INTEGER DEFAULT 20,
            gender TEXT DEFAULT 'male',
            activity REAL DEFAULT 1.55,
            goal_rate REAL DEFAULT 0,
            bmi REAL,
            water_goal_ml INTEGER DEFAULT 2500,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE meal_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            food_code TEXT NOT NULL,
            log_date TEXT NOT NULL,
            meal_type TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit_type TEXT NOT NULL CHECK(unit_type IN ('grams', 'serving')),
            serving_label TEXT,
            total_kcal REAL NOT NULL,
            total_protein_g REAL NOT NULL,
            total_carb_g REAL NOT NULL,
            total_fat_g REAL NOT NULL,
            micros_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY (food_code) REFERENCES foods(food_code)
        );

        CREATE INDEX idx_logs_user_date ON meal_logs(user_id, log_date);

        CREATE TABLE water_logs (
            user_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            ml INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, log_date),
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
    """)

    cur.executemany("""
        INSERT INTO foods (
            food_code, food_name, energy_kcal, protein_g, carb_g, fat_g,
            fibre_g, calcium_mg, iron_mg, servings_unit, unit_serving_kcal,
            unit_serving_protein_g, unit_serving_carb_g, unit_serving_fat_g,
            unit_serving_fibre_g, source, shared_micros_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, records)

    conn.commit()
    conn.close()
    print(f"Created '{DB_FILE}' with {len(records)} INDB foods and 4 tables.")


if __name__ == "__main__":
    create_database()