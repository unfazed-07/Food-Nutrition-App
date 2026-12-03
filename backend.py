import sqlite3
from flask import Flask, request, jsonify, session, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = "change-this-secret-key"
DB = "nutrition.db"


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_profile_columns():
    cols = [
        "height_cm REAL",
        "weight_kg REAL",
        "age INTEGER DEFAULT 20",
        "gender TEXT DEFAULT 'male'",
        "activity REAL DEFAULT 1.55",
        "goal_rate REAL DEFAULT 0",
        "bmi REAL",
    ]
    with db() as conn:
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        for col in cols:
            if col.split()[0] not in existing:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col}")


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/dashboard")
def dashboard():
    page = "dashboard.html" if "user_id" in session else "index.html"
    return send_from_directory("static", page)


@app.post("/api/register")
def register():
    d = request.json
    try:
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (d["username"].strip(), generate_password_hash(d["password"])),
            )
            session["user_id"] = cur.lastrowid
        return jsonify({"ok": True})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username taken"}), 400


@app.post("/api/login")
def login():
    d = request.json
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (d["username"].strip(),)).fetchone()
    if not user or not check_password_hash(user["password_hash"], d["password"]):
        return jsonify({"error": "Invalid credentials"}), 401
    session["user_id"] = user["user_id"]
    return jsonify({"ok": True})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.post("/api/profile")
def update_profile():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401

    d = request.json
    h = float(d["height_cm"])
    w = float(d["weight_kg"])
    age = int(d["age"])
    gender = d["gender"]
    activity = float(d["activity"])
    goal_rate = float(d["goal_rate"])

    bmi = round(w / ((h / 100) ** 2), 1)
    bmr = (10 * w) + (6.25 * h) - (5 * age) + (5 if gender == "male" else -161)
    tdee = bmr * activity
    cal_goal = max(1200, round(tdee + (goal_rate * 1100)))
    pro_goal = round(w * 1.6)

    with db() as conn:
        conn.execute(
            """UPDATE users SET height_cm=?, weight_kg=?, age=?, gender=?, activity=?,
               goal_rate=?, bmi=?, daily_calorie_goal=?, daily_protein_goal=? WHERE user_id=?""",
            (h, w, age, gender, activity, goal_rate, bmi, cal_goal, pro_goal, uid),
        )
    return jsonify({"bmi": bmi, "daily_calorie_goal": cal_goal, "daily_protein_goal": pro_goal})


@app.get("/api/foods")
def search_foods():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    with db() as conn:
        rows = conn.execute(
            "SELECT food_code, food_name, energy_kcal, protein_g, carb_g, fat_g, servings_unit, unit_serving_kcal, unit_serving_protein_g FROM foods WHERE food_name LIKE ? LIMIT 20",
            (f"%{q}%",),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/logs", methods=["GET", "POST"])
def logs():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401

    with db() as conn:
        if request.method == "GET":
            user = conn.execute(
                "SELECT username, height_cm, weight_kg, age, gender, activity, goal_rate, bmi, daily_calorie_goal, daily_protein_goal FROM users WHERE user_id = ?",
                (uid,),
            ).fetchone()
            rows = conn.execute(
                """SELECT m.*, f.food_name, f.servings_unit FROM meal_logs m
                   JOIN foods f ON m.food_code = f.food_code
                   WHERE m.user_id = ? AND m.log_date = ? ORDER BY m.log_id DESC""",
                (uid, request.args.get("date")),
            ).fetchall()
            return jsonify({"user": dict(user), "logs": [dict(r) for r in rows]})

        d = request.json
        food = conn.execute("SELECT * FROM foods WHERE food_code = ?", (d["food_code"],)).fetchone()
        qty = float(d["quantity"])
        if d["unit_type"] == "grams":
            m = [round(food[c] * (qty / 100), 1) for c in ("energy_kcal", "protein_g", "carb_g", "fat_g")]
        else:
            m = [round(food[c] * qty, 1) for c in ("unit_serving_kcal", "unit_serving_protein_g", "unit_serving_carb_g", "unit_serving_fat_g")]

        conn.execute(
            """INSERT INTO meal_logs (user_id, food_code, log_date, meal_type, quantity, unit_type, total_kcal, total_protein_g, total_carb_g, total_fat_g)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (uid, d["food_code"], d["log_date"], d["meal_type"], qty, d["unit_type"], *m),
        )
    return jsonify({"ok": True})


@app.delete("/api/logs/<int:log_id>")
def delete_log(log_id):
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "Unauthorized"}), 401
    with db() as conn:
        conn.execute("DELETE FROM meal_logs WHERE log_id = ? AND user_id = ?", (log_id, uid))
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_profile_columns()
    app.run(debug=True, port=5000)