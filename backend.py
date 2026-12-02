import sqlite3
from flask import Flask, request, jsonify, session, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = "super-secret-college-project-key"
DB_FILE = "nutrition.db"


def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


# --- Serve HTML Pages ---
@app.route("/")
def home():
    return send_from_directory("static", "index.html")


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return send_from_directory("static", "index.html")
    return send_from_directory("static", "dashboard.html")


# --- Auth Endpoints ---
@app.route("/api/register", methods=["POST"])
def register():
    data = request.json
    username = data.get("username", "").strip()
    password = data.get("password", "")
    cal_goal = float(data.get("daily_calorie_goal", 2000))
    pro_goal = float(data.get("daily_protein_goal", 100))

    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, daily_calorie_goal, daily_protein_goal) VALUES (?, ?, ?, ?)",
            (username, generate_password_hash(password), cal_goal, pro_goal),
        )
        conn.commit()
        session["user_id"] = cur.lastrowid
        session["username"] = username
        return jsonify({"message": "Registered successfully"})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username already exists"}), 400
    finally:
        conn.close()


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    username = data.get("username", "").strip()
    password = data.get("password", "")

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password"}), 401

    session["user_id"] = user["user_id"]
    session["username"] = user["username"]
    return jsonify({"message": "Logged in"})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


# --- Food Search Endpoint ---
@app.route("/api/foods", methods=["GET"])
def search_foods():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])

    conn = get_db()
    rows = conn.execute(
        """
        SELECT food_code, food_name, energy_kcal, protein_g, carb_g, fat_g,
               servings_unit, unit_serving_kcal, unit_serving_protein_g,
               unit_serving_carb_g, unit_serving_fat_g
        FROM foods
        WHERE food_name LIKE ?
        LIMIT 20
        """,
        (f"%{q}%",),
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# --- Meal Logs & History Endpoints ---
@app.route("/api/logs", methods=["GET"])
def get_logs():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    log_date = request.args.get("date")
    conn = get_db()

    user = conn.execute(
        "SELECT username, daily_calorie_goal, daily_protein_goal FROM users WHERE user_id = ?",
        (session["user_id"],),
    ).fetchone()

    logs = conn.execute(
        """
        SELECT m.log_id, f.food_name, f.servings_unit, m.meal_type,
               m.quantity, m.unit_type, m.total_kcal, m.total_protein_g,
               m.total_carb_g, m.total_fat_g
        FROM meal_logs m
        JOIN foods f ON m.food_code = f.food_code
        WHERE m.user_id = ? AND m.log_date = ?
        ORDER BY m.log_id DESC
        """,
        (session["user_id"], log_date),
    ).fetchall()
    conn.close()

    return jsonify({
        "user": dict(user),
        "logs": [dict(r) for r in logs],
    })


@app.route("/api/logs", methods=["POST"])
def add_log():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json
    food_code = data["food_code"]
    log_date = data["log_date"]
    meal_type = data["meal_type"]
    quantity = float(data["quantity"])
    unit_type = data["unit_type"]  # 'grams' or 'serving'

    conn = get_db()
    food = conn.execute("SELECT * FROM foods WHERE food_code = ?", (food_code,)).fetchone()
    if not food:
        conn.close()
        return jsonify({"error": "Food not found"}), 404

    if unit_type == "grams":
        factor = quantity / 100.0
        kcal = round(food["energy_kcal"] * factor, 1)
        protein = round(food["protein_g"] * factor, 1)
        carb = round(food["carb_g"] * factor, 1)
        fat = round(food["fat_g"] * factor, 1)
    else:
        kcal = round(food["unit_serving_kcal"] * quantity, 1)
        protein = round(food["unit_serving_protein_g"] * quantity, 1)
        carb = round(food["unit_serving_carb_g"] * quantity, 1)
        fat = round(food["unit_serving_fat_g"] * quantity, 1)

    conn.execute(
        """
        INSERT INTO meal_logs
        (user_id, food_code, log_date, meal_type, quantity, unit_type,
         total_kcal, total_protein_g, total_carb_g, total_fat_g)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session["user_id"], food_code, log_date, meal_type, quantity, unit_type,
         kcal, protein, carb, fat),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Meal added"})


@app.route("/api/logs/<int:log_id>", methods=["DELETE"])
def delete_log(log_id):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    conn.execute(
        "DELETE FROM meal_logs WHERE log_id = ? AND user_id = ?",
        (log_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Deleted"})


if __name__ == "__main__":
    app.run(debug=True, port=5000)