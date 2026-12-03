import base64
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

import pandas as pd
from flask import Flask, Response, jsonify, redirect, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

import shutil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SOURCE_DB = os.path.join(BASE_DIR, "nutrition.db")
if os.environ.get("VERCEL"):
    DB = "/tmp/nutrition.db"
    if not os.path.exists(DB) and os.path.exists(SOURCE_DB):
        shutil.copy2(SOURCE_DB, DB)
else:
    DB = SOURCE_DB

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "nutrition.db")
EXCEL_FILE = os.path.join(BASE_DIR, "INDB.xlsx")
ENV_FILE = os.path.join(BASE_DIR, ".env")

# Load .env cleanly without external dependencies
if os.path.exists(ENV_FILE):
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="")
app.secret_key = os.environ.get("SECRET_KEY", "nutritrack-crono-secret-key")

# Widely available nutrients shared 1-to-1 by INDB and FatSecret food.get.v2
SHARED_MICROS = [
    "fibre_g", "sugar_g", "sat_fat_g", "cholesterol_mg",
    "calcium_mg", "iron_mg", "potassium_mg", "sodium_mg",
    "vit_a_ug", "vit_c_mg", "vit_d_ug",
]


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def safe_float(val, default=0.0):
    try:
        v = float(val)
        return default if pd.isna(v) else v
    except (TypeError, ValueError):
        return default


def init_db():
    with db() as conn:
        # Ensure user profile columns exist
        u_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        for col in [
            "height_cm REAL", "weight_kg REAL", "age INTEGER DEFAULT 20",
            "gender TEXT DEFAULT 'male'", "activity REAL DEFAULT 1.55",
            "goal_rate REAL DEFAULT 0", "bmi REAL", "water_goal_ml INTEGER DEFAULT 2500",
        ]:
            if col.split()[0] not in u_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col}")

        # Ensure meal_logs supports custom serving labels & exact micros snapshot
        m_cols = {r["name"] for r in conn.execute("PRAGMA table_info(meal_logs)")}
        for col in ["serving_label TEXT", "micros_json TEXT"]:
            if col.split()[0] not in m_cols:
                conn.execute(f"ALTER TABLE meal_logs ADD COLUMN {col}")

        # Ensure foods stores unified shared micros JSON + source
        f_cols = {r["name"] for r in conn.execute("PRAGMA table_info(foods)")}
        for col in ["source TEXT DEFAULT 'indb'", "shared_micros_json TEXT"]:
            if col.split()[0] not in f_cols:
                conn.execute(f"ALTER TABLE foods ADD COLUMN {col}")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS water_logs (
                user_id INTEGER NOT NULL,
                log_date TEXT NOT NULL,
                ml INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, log_date),
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
        """)

        # One-time sync of widely available micros from INDB.xlsx
        missing = conn.execute(
            "SELECT COUNT(*) FROM foods WHERE source = 'indb' AND shared_micros_json IS NULL"
        ).fetchone()[0]
        if missing > 0 and os.path.exists(EXCEL_FILE):
            df = pd.read_excel(EXCEL_FILE, sheet_name="Nutrient Data")
            updates = []
            for _, r in df.iterrows():
                code = str(r["food_code"]).strip()

                def extract(prefix=""):
                    return {
                        "fibre_g": round(safe_float(r.get(f"{prefix}fibre_g")), 2),
                        "sugar_g": round(safe_float(r.get(f"{prefix}freesugar_g")), 2),
                        "sat_fat_g": round(safe_float(r.get(f"{prefix}sfa_mg")) / 1000.0, 2),
                        "cholesterol_mg": round(safe_float(r.get(f"{prefix}cholesterol_mg")), 2),
                        "calcium_mg": round(safe_float(r.get(f"{prefix}calcium_mg")), 2),
                        "iron_mg": round(safe_float(r.get(f"{prefix}iron_mg")), 2),
                        "potassium_mg": round(safe_float(r.get(f"{prefix}potassium_mg")), 2),
                        "sodium_mg": round(safe_float(r.get(f"{prefix}sodium_mg")), 2),
                        "vit_a_ug": round(safe_float(r.get(f"{prefix}vita_ug")), 2),
                        "vit_c_mg": round(safe_float(r.get(f"{prefix}vitc_mg")), 2),
                        "vit_d_ug": round(
                            safe_float(r.get(f"{prefix}vitd2_ug")) + safe_float(r.get(f"{prefix}vitd3_ug")), 2
                        ),
                    }

                g100 = extract("")
                serv = extract("unit_serving_")
                # Fallback to per-100g if unit serving is all zeros
                if sum(serv.values()) == 0:
                    serv = g100
                updates.append((json.dumps({"g100": g100, "serv": serv}), code))
            conn.executemany("UPDATE foods SET shared_micros_json = ? WHERE food_code = ?", updates)


# --- FatSecret REST API OAuth 1.0 Client (Standard Library Only) ---
def fatsecret_call(extra_params):
    key = os.environ.get("FATSECRET_CONSUMER_KEY", "").strip()
    secret = os.environ.get("FATSECRET_CONSUMER_SECRET", "").strip()
    if not key or not secret or "your_consumer" in key:
        return None, "Set FATSECRET_CONSUMER_KEY and FATSECRET_CONSUMER_SECRET in your .env file."

    url = "https://platform.fatsecret.com/rest/server.api"
    params = {
        "format": "json",
        "oauth_consumer_key": key,
        "oauth_nonce": secrets.token_hex(12),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_version": "1.0",
        **{k: str(v) for k, v in extra_params.items()},
    }

    enc = lambda s: urllib.parse.quote(str(s), safe="")
    sorted_pairs = sorted((enc(k), enc(v)) for k, v in params.items())
    norm_params = "&".join(f"{k}={v}" for k, v in sorted_pairs)
    base_str = f"GET&{enc(url)}&{enc(norm_params)}"
    signing_key = f"{enc(secret)}&"
    sig = base64.b64encode(hmac.new(signing_key.encode(), base_str.encode(), hashlib.sha1).digest()).decode()

    params["oauth_signature"] = sig
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    try:
        req = urllib.request.Request(full_url, headers={"User-Agent": "NutriTrackApp/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if "error" in data:
                return None, data["error"].get("message", "FatSecret API error")
            return data, None
    except Exception as e:
        return None, f"FatSecret request failed: {e}"


@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


# --- Pages ---
def protected(page):
    return send_from_directory(app.static_folder, page) if "user_id" in session else redirect("/")


@app.get("/")
def index():
    return redirect("/diary") if "user_id" in session else send_from_directory(app.static_folder, "index.html")


@app.get("/diary")
def page_diary():
    return protected("diary.html")


@app.get("/trends")
def page_trends():
    return protected("trends.html")


@app.get("/profile")
def page_profile():
    return protected("profile.html")


# --- Auth ---
@app.post("/api/register")
def register():
    d = request.get_json(silent=True) or {}
    u, p = d.get("username", "").strip(), d.get("password", "")
    if not u or not p:
        return jsonify({"error": "Username and password required"}), 400
    try:
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)", (u, generate_password_hash(p))
            )
            session["user_id"] = cur.lastrowid
        return jsonify({"ok": True})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username already exists"}), 400


@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (d.get("username", "").strip(),)).fetchone()
    if not user or not check_password_hash(user["password_hash"], d.get("password", "")):
        return jsonify({"error": "Invalid username or password"}), 401
    session["user_id"] = user["user_id"]
    return jsonify({"ok": True})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


# --- Profile & BMI ---
@app.route("/api/profile", methods=["GET", "POST"])
def profile():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401

    with db() as conn:
        if request.method == "GET":
            row = conn.execute(
                """SELECT username, height_cm, weight_kg, age, gender, activity, goal_rate,
                          bmi, daily_calorie_goal, daily_protein_goal, water_goal_ml
                   FROM users WHERE user_id = ?""",
                (uid,),
            ).fetchone()
            return jsonify(dict(row))

        d = request.get_json(silent=True) or {}
        h, w, age = float(d["height_cm"]), float(d["weight_kg"]), int(d["age"])
        gender, activity, goal_rate = d["gender"], float(d["activity"]), float(d["goal_rate"])
        water_goal = int(d.get("water_goal_ml") or max(2000, round(w * 35 / 250) * 250))

        bmi = round(w / ((h / 100) ** 2), 1)
        bmr = round((10 * w) + (6.25 * h) - (5 * age) + (5 if gender == "male" else -161))
        tdee = round(bmr * activity)
        cal_goal = max(1200, round(tdee + (goal_rate * 1100)))
        pro_goal = round(w * 1.6)

        conn.execute(
            """UPDATE users SET height_cm=?, weight_kg=?, age=?, gender=?, activity=?, goal_rate=?,
               bmi=?, daily_calorie_goal=?, daily_protein_goal=?, water_goal_ml=? WHERE user_id=?""",
            (h, w, age, gender, activity, goal_rate, bmi, cal_goal, pro_goal, water_goal, uid),
        )
    return jsonify({
        "bmi": bmi, "bmr": bmr, "tdee": tdee,
        "daily_calorie_goal": cal_goal, "daily_protein_goal": pro_goal, "water_goal_ml": water_goal,
    })


# --- Hybrid Food Search (INDB Local SQL + FatSecret API) ---
@app.get("/api/foods/indb")
def search_indb():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    with db() as conn:
        rows = conn.execute(
            """SELECT food_code, food_name, energy_kcal, protein_g, carb_g, fat_g,
                      servings_unit, unit_serving_kcal, unit_serving_protein_g,
                      unit_serving_carb_g, unit_serving_fat_g
               FROM foods WHERE source = 'indb' AND food_name LIKE ? LIMIT 20""",
            (f"%{q}%",),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/foods/fatsecret")
def search_fatsecret():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"items": []})
    data, err = fatsecret_call({"method": "foods.search", "search_expression": q, "max_results": 15})
    if err:
        return jsonify({"error": err, "items": []}), 400

    foods = data.get("foods", {}).get("food", [])
    if isinstance(foods, dict):
        foods = [foods]
    items = [
        {
            "food_id": f.get("food_id"),
            "food_name": f.get("food_name"),
            "brand_name": f.get("brand_name", ""),
            "food_description": f.get("food_description", ""),
        }
        for f in foods
    ]
    return jsonify({"items": items})


@app.get("/api/foods/fatsecret/<food_id>")
def get_fatsecret_food(food_id):
    data, err = fatsecret_call({"method": "food.get.v2", "food_id": food_id})
    if err:
        return jsonify({"error": err}), 400

    food = data.get("food", {})
    servings = food.get("servings", {}).get("serving", [])
    if isinstance(servings, dict):
        servings = [servings]

    parsed = []
    for s in servings:
        parsed.append({
            "serving_id": s.get("serving_id"),
            "description": s.get("serving_description", "1 serving"),
            "calories": round(safe_float(s.get("calories")), 1),
            "protein": round(safe_float(s.get("protein")), 1),
            "carb": round(safe_float(s.get("carbohydrate")), 1),
            "fat": round(safe_float(s.get("fat")), 1),
            "micros": {
                "fibre_g": round(safe_float(s.get("fiber")), 2),
                "sugar_g": round(safe_float(s.get("sugar")), 2),
                "sat_fat_g": round(safe_float(s.get("saturated_fat")), 2),
                "cholesterol_mg": round(safe_float(s.get("cholesterol")), 2),
                "calcium_mg": round(safe_float(s.get("calcium")), 2),
                "iron_mg": round(safe_float(s.get("iron")), 2),
                "potassium_mg": round(safe_float(s.get("potassium")), 2),
                "sodium_mg": round(safe_float(s.get("sodium")), 2),
                "vit_a_ug": round(safe_float(s.get("vitamin_a")), 2),
                "vit_c_mg": round(safe_float(s.get("vitamin_c")), 2),
                "vit_d_ug": round(safe_float(s.get("vitamin_d")), 2),
            },
        })

    name = food.get("food_name", "Food")
    brand = food.get("brand_name")
    return jsonify({
        "food_id": food_id,
        "food_name": f"{name} ({brand})" if brand else name,
        "servings": parsed,
    })


# --- Diary Meal Logs & Hydration ---
@app.route("/api/logs", methods=["GET", "POST"])
def logs():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401

    with db() as conn:
        if request.method == "GET":
            log_date = request.args.get("date") or date.today().isoformat()
            user = conn.execute(
                """SELECT username, daily_calorie_goal, daily_protein_goal, water_goal_ml, bmi, weight_kg
                   FROM users WHERE user_id = ?""",
                (uid,),
            ).fetchone()
            rows = conn.execute(
                """SELECT m.*, f.food_name, f.servings_unit, f.source, f.shared_micros_json
                   FROM meal_logs m
                   JOIN foods f ON m.food_code = f.food_code
                   WHERE m.user_id = ? AND m.log_date = ? ORDER BY m.log_id DESC""",
                (uid, log_date),
            ).fetchall()
            water = conn.execute(
                "SELECT ml FROM water_logs WHERE user_id = ? AND log_date = ?", (uid, log_date)
            ).fetchone()

            totals_micro = {k: 0.0 for k in SHARED_MICROS}
            items = []
            for r in rows:
                it = dict(r)
                saved_m = it.pop("micros_json", None)
                food_m = it.pop("shared_micros_json", None)

                if saved_m:
                    m_dict = json.loads(saved_m)
                    for k in SHARED_MICROS:
                        totals_micro[k] += safe_float(m_dict.get(k))
                elif food_m:
                    nd = json.loads(food_m)
                    src = nd["g100"] if it["unit_type"] == "grams" else nd["serv"]
                    mult = it["quantity"] / 100.0 if it["unit_type"] == "grams" else it["quantity"]
                    for k in SHARED_MICROS:
                        totals_micro[k] += safe_float(src.get(k)) * mult
                items.append(it)

            return jsonify({
                "user": dict(user),
                "logs": items,
                "micros": {k: round(v, 2) for k, v in totals_micro.items()},
                "water_ml": water["ml"] if water else 0,
            })

        # POST: Log either an INDB food or a FatSecret food
        d = request.get_json(silent=True) or {}
        source = d.get("source", "indb")
        qty = float(d["quantity"])

        if source == "fatsecret":
            code = f"FS_{d['food_id']}"
            s = d["serving"]
            kcal = round(safe_float(s["calories"]) * qty, 1)
            pro = round(safe_float(s["protein"]) * qty, 1)
            carb = round(safe_float(s["carb"]) * qty, 1)
            fat = round(safe_float(s["fat"]) * qty, 1)
            micros = {k: round(safe_float(s["micros"].get(k)) * qty, 2) for k in SHARED_MICROS}
            label = f"{qty:g} × {s['description']}"

            # Cache FatSecret food in SQLite foods table so FK & offline history work seamlessly
            conn.execute(
                """INSERT OR REPLACE INTO foods
                   (food_code, food_name, energy_kcal, protein_g, carb_g, fat_g, fibre_g,
                    calcium_mg, iron_mg, servings_unit, unit_serving_kcal, unit_serving_protein_g,
                    unit_serving_carb_g, unit_serving_fat_g, unit_serving_fibre_g, source)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'fatsecret')""",
                (code, d["food_name"], s["calories"], s["protein"], s["carb"], s["fat"],
                 s["micros"]["fibre_g"], s["micros"]["calcium_mg"], s["micros"]["iron_mg"],
                 s["description"], s["calories"], s["protein"], s["carb"], s["fat"], s["micros"]["fibre_g"]),
            )
            conn.execute(
                """INSERT INTO meal_logs
                   (user_id, food_code, log_date, meal_type, quantity, unit_type, serving_label,
                    total_kcal, total_protein_g, total_carb_g, total_fat_g, micros_json)
                   VALUES (?, ?, ?, ?, ?, 'serving', ?, ?, ?, ?, ?, ?)""",
                (uid, code, d["log_date"], d["meal_type"], qty, label, kcal, pro, carb, fat, json.dumps(micros)),
            )
        else:
            food = conn.execute("SELECT * FROM foods WHERE food_code = ?", (d["food_code"],)).fetchone()
            if not food:
                return jsonify({"error": "Food not found"}), 404
            unit_type = d["unit_type"]
            if unit_type == "grams":
                mult = qty / 100.0
                kcal, pro, carb, fat = [round(food[c] * mult, 1) for c in ("energy_kcal", "protein_g", "carb_g", "fat_g")]
                label = f"{qty:g} g"
            else:
                mult = qty
                kcal, pro, carb, fat = [
                    round(food[c] * mult, 1)
                    for c in ("unit_serving_kcal", "unit_serving_protein_g", "unit_serving_carb_g", "unit_serving_fat_g")
                ]
                label = f"{qty:g} {food['servings_unit']}"

            nd = json.loads(food["shared_micros_json"] or '{"g100":{},"serv":{}}')
            src_m = nd["g100"] if unit_type == "grams" else nd["serv"]
            micros = {k: round(safe_float(src_m.get(k)) * mult, 2) for k in SHARED_MICROS}

            conn.execute(
                """INSERT INTO meal_logs
                   (user_id, food_code, log_date, meal_type, quantity, unit_type, serving_label,
                    total_kcal, total_protein_g, total_carb_g, total_fat_g, micros_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (uid, d["food_code"], d["log_date"], d["meal_type"], qty, unit_type, label,
                 kcal, pro, carb, fat, json.dumps(micros)),
            )
    return jsonify({"ok": True})


@app.post("/api/logs/copy-yesterday")
def copy_yesterday():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    target = (request.get_json(silent=True) or {}).get("date")
    prev = (datetime.strptime(target, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    with db() as conn:
        rows = conn.execute(
            """SELECT food_code, meal_type, quantity, unit_type, serving_label,
                      total_kcal, total_protein_g, total_carb_g, total_fat_g, micros_json
               FROM meal_logs WHERE user_id = ? AND log_date = ?""",
            (uid, prev),
        ).fetchall()
        if not rows:
            return jsonify({"error": f"No meals logged on {prev}"}), 404
        conn.executemany(
            """INSERT INTO meal_logs
               (user_id, food_code, log_date, meal_type, quantity, unit_type, serving_label,
                total_kcal, total_protein_g, total_carb_g, total_fat_g, micros_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(uid, r["food_code"], target, r["meal_type"], r["quantity"], r["unit_type"], r["serving_label"],
              r["total_kcal"], r["total_protein_g"], r["total_carb_g"], r["total_fat_g"], r["micros_json"]) for r in rows],
        )
    return jsonify({"copied": len(rows)})


@app.delete("/api/logs/<int:log_id>")
def delete_log(log_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    with db() as conn:
        conn.execute("DELETE FROM meal_logs WHERE log_id = ? AND user_id = ?", (log_id, uid))
    return jsonify({"ok": True})


@app.delete("/api/logs/date/<log_date>")
def delete_day_logs(log_date):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    with db() as conn:
        conn.execute("DELETE FROM meal_logs WHERE log_date = ? AND user_id = ?", (log_date, uid))
    return jsonify({"ok": True})


@app.post("/api/water")
def update_water():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    d = request.get_json(silent=True) or {}
    log_date = d.get("date") or date.today().isoformat()
    delta = int(d.get("delta_ml", 250))
    with db() as conn:
        row = conn.execute("SELECT ml FROM water_logs WHERE user_id = ? AND log_date = ?", (uid, log_date)).fetchone()
        new_ml = max(0, (row["ml"] if row else 0) + delta)
        conn.execute(
            "INSERT INTO water_logs (user_id, log_date, ml) VALUES (?, ?, ?) ON CONFLICT(user_id, log_date) DO UPDATE SET ml = excluded.ml",
            (uid, log_date, new_ml),
        )
    return jsonify({"water_ml": new_ml})


# --- 7-Day Trends, Averages & SQL History ---
@app.get("/api/trends")
def trends():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401

    today = date.today()
    days_7 = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]

    with db() as conn:
        user = conn.execute(
            "SELECT username, daily_calorie_goal, daily_protein_goal, water_goal_ml FROM users WHERE user_id = ?",
            (uid,),
        ).fetchone()
        raw_7 = conn.execute(
            """SELECT m.log_date, m.quantity, m.unit_type, m.total_kcal, m.total_protein_g,
                      m.total_carb_g, m.total_fat_g, m.micros_json, f.shared_micros_json
               FROM meal_logs m JOIN foods f ON m.food_code = f.food_code
               WHERE m.user_id = ? AND m.log_date >= ?""",
            (uid, days_7[0]),
        ).fetchall()
        water_7 = {
            r["log_date"]: r["ml"]
            for r in conn.execute("SELECT log_date, ml FROM water_logs WHERE user_id = ? AND log_date >= ?", (uid, days_7[0]))
        }
        history = conn.execute(
            """SELECT log_date, COUNT(*) AS items, ROUND(SUM(total_kcal),1) AS kcal,
                      ROUND(SUM(total_protein_g),1) AS protein, ROUND(SUM(total_carb_g),1) AS carb,
                      ROUND(SUM(total_fat_g),1) AS fat
               FROM meal_logs WHERE user_id = ? GROUP BY log_date ORDER BY log_date DESC LIMIT 60""",
            (uid,),
        ).fetchall()
        all_dates = {r["log_date"] for r in conn.execute("SELECT DISTINCT log_date FROM meal_logs WHERE user_id = ?", (uid,))}

    streak, check = 0, today
    if check.isoformat() not in all_dates:
        check = today - timedelta(days=1)
    while check.isoformat() in all_dates:
        streak += 1
        check -= timedelta(days=1)

    by_day = {d: {"log_date": d, "kcal": 0.0, "protein": 0.0, "carb": 0.0, "fat": 0.0, "water": water_7.get(d, 0)} for d in days_7}
    micro_sums = {k: 0.0 for k in SHARED_MICROS}

    for r in raw_7:
        d = r["log_date"]
        if d in by_day:
            by_day[d]["kcal"] += r["total_kcal"]
            by_day[d]["protein"] += r["total_protein_g"]
            by_day[d]["carb"] += r["total_carb_g"]
            by_day[d]["fat"] += r["total_fat_g"]
            if r["micros_json"]:
                md = json.loads(r["micros_json"])
                for k in SHARED_MICROS:
                    micro_sums[k] += safe_float(md.get(k))
            elif r["shared_micros_json"]:
                nd = json.loads(r["shared_micros_json"])
                src = nd["g100"] if r["unit_type"] == "grams" else nd["serv"]
                mult = r["quantity"] / 100.0 if r["unit_type"] == "grams" else r["quantity"]
                for k in SHARED_MICROS:
                    micro_sums[k] += safe_float(src.get(k)) * mult

    daily_7 = [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in by_day[d].items()} for d in days_7]
    active = [d for d in daily_7 if d["kcal"] > 0]
    n = len(active) or 1

    return jsonify({
        "goal_kcal": user["daily_calorie_goal"],
        "goal_protein": user["daily_protein_goal"],
        "goal_water": user["water_goal_ml"],
        "active_days": len(active),
        "streak": streak,
        "avg_7": {
            "kcal": round(sum(d["kcal"] for d in active) / n, 1),
            "protein": round(sum(d["protein"] for d in active) / n, 1),
            "carb": round(sum(d["carb"] for d in active) / n, 1),
            "fat": round(sum(d["fat"] for d in active) / n, 1),
            "water": round(sum(d["water"] for d in daily_7) / 7),
        },
        "avg_micros_7": {k: round(v / n, 2) for k, v in micro_sums.items()},
        "daily_7": daily_7,
        "history": [dict(r) for r in history],
    })


@app.get("/api/export/csv")
def export_csv():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    with db() as conn:
        rows = conn.execute(
            """SELECT m.log_date, m.meal_type, f.food_name, COALESCE(m.serving_label, m.quantity || ' ' || m.unit_type) AS portion,
                      m.total_kcal, m.total_protein_g, m.total_carb_g, m.total_fat_g
               FROM meal_logs m JOIN foods f ON m.food_code = f.food_code
               WHERE m.user_id = ? ORDER BY m.log_date DESC, m.log_id DESC""",
            (uid,),
        ).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Meal", "Food", "Portion", "Calories (kcal)", "Protein (g)", "Carbs (g)", "Fat (g)"])
    for r in rows:
        w.writerow([r["log_date"], r["meal_type"], r["food_name"], r["portion"],
                    r["total_kcal"], r["total_protein_g"], r["total_carb_g"], r["total_fat_g"]])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=nutrition_diary.csv"})


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)