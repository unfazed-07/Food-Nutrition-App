import sqlite3
import pandas as pd

EXCEL_FILE = r"C:\Users\Divyansh Sharma\My_work\Second Year\Project\Food Nutrition App\INDB.xlsx"
DB_FILE = "nutrition.db"


def create_database():
    # 1. Read the Excel sheet
    xls = pd.ExcelFile(EXCEL_FILE)
    df = pd.read_excel(xls, sheet_name="Nutrient Data")

    # 2. Select and clean required columns
    selected_cols = {
        "food_code": "food_code",
        "food_name": "food_name",
        "energy_kcal": "energy_kcal",
        "protein_g": "protein_g",
        "carb_g": "carb_g",
        "fat_g": "fat_g",
        "fibre_g": "fibre_g",
        "calcium_mg": "calcium_mg",
        "iron_mg": "iron_mg",
        "servings_unit": "servings_unit",
        "unit_serving_energy_kcal": "unit_serving_kcal",
        "unit_serving_protein_g": "unit_serving_protein_g",
        "unit_serving_carb_g": "unit_serving_carb_g",
        "unit_serving_fat_g": "unit_serving_fat_g",
        "unit_serving_fibre_g": "unit_serving_fibre_g",
    }

    foods_df = df[list(selected_cols.keys())].rename(columns=selected_cols).copy()

    # Clean text and handle missing serving values (97 items lack servings_unit)
    foods_df["food_code"] = foods_df["food_code"].astype(str).str.strip()
    foods_df["food_name"] = foods_df["food_name"].astype(str).str.strip()
    foods_df["servings_unit"] = foods_df["servings_unit"].fillna("100g").str.strip()

    # Round numeric columns to 2 decimal places and fill missing serving macros with per-100g defaults
    numeric_cols = [
        "energy_kcal", "protein_g", "carb_g", "fat_g", "fibre_g",
        "calcium_mg", "iron_mg", "unit_serving_kcal", "unit_serving_protein_g",
        "unit_serving_carb_g", "unit_serving_fat_g", "unit_serving_fibre_g",
    ]
    for col in numeric_cols:
        foods_df[col] = pd.to_numeric(foods_df[col], errors="coerce").round(2)

    foods_df["unit_serving_kcal"] = foods_df["unit_serving_kcal"].fillna(foods_df["energy_kcal"])
    foods_df["unit_serving_protein_g"] = foods_df["unit_serving_protein_g"].fillna(foods_df["protein_g"])
    foods_df["unit_serving_carb_g"] = foods_df["unit_serving_carb_g"].fillna(foods_df["carb_g"])
    foods_df["unit_serving_fat_g"] = foods_df["unit_serving_fat_g"].fillna(foods_df["fat_g"])
    foods_df["unit_serving_fibre_g"] = foods_df["unit_serving_fibre_g"].fillna(foods_df["fibre_g"])

    # 3. Connect to SQLite and create all 3 tables
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    cursor.executescript("""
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
            unit_serving_fibre_g REAL
        );

        CREATE INDEX idx_foods_name ON foods(food_name);

        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            daily_calorie_goal REAL NOT NULL DEFAULT 2000,
            daily_protein_goal REAL NOT NULL DEFAULT 100,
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
            total_kcal REAL NOT NULL,
            total_protein_g REAL NOT NULL,
            total_carb_g REAL NOT NULL,
            total_fat_g REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY (food_code) REFERENCES foods(food_code)
        );

        CREATE INDEX idx_logs_user_date ON meal_logs(user_id, log_date);
    """)

    # 4. Bulk-insert all 1,014 food items into the foods table
    foods_df.to_sql("foods", conn, if_exists="append", index=False)

    conn.commit()
    conn.close()
    print(f"Successfully created '{DB_FILE}' with {len(foods_df)} food items and 3 tables.")


if __name__ == "__main__":
    create_database()