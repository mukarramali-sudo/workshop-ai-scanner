import io
import os
import json
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, request, send_file, jsonify, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from google import genai
from google.genai import types
from PIL import Image, ImageOps

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "uae-workshop-secret-2026")
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

def get_db():
    conn = sqlite3.connect("workshop.db")
    conn.row_factory = sqlite3.Row
    return conn

def db_exec(query, params=(), fetchone=False, fetchall=False):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(query, params)
    res = None
    if fetchone:
        row = cur.fetchone()
        res = dict(row) if row else None
    elif fetchall:
        rows = cur.fetchall()
        res = [dict(r) for r in rows]
    conn.commit()
    cur.close()
    conn.close()
    return res

def init_db():
    db_exec("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            full_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    db_exec("""
        CREATE TABLE IF NOT EXISTS checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT NOT NULL,
            owner_name TEXT,
            emirate TEXT,
            plate_code TEXT,
            plate_number TEXT,
            mulkiya_plate TEXT,
            car_plate TEXT,
            plate_match INTEGER DEFAULT 1,
            vin_chassis TEXT,
            car_make_model TEXT,
            engine_type TEXT,
            expiry_date TEXT,
            odometer_km TEXT,
            fuel_level TEXT,
            warning_lights TEXT,
            exterior_condition TEXT,
            reception_user TEXT,
            driver_user TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    db_exec("""
        CREATE TABLE IF NOT EXISTS ai_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stage TEXT NOT NULL,
            actor TEXT NOT NULL,
            checkin_id INTEGER,
            model_used TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT,
            raw_output TEXT,
            created_at TEXT NOT NULL
        )
    """)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    admin_u = os.environ.get("ADMIN_USERNAME", "admin")
    admin_p = os.environ.get("ADMIN_PASSWORD", "admin@123")

    if not db_exec("SELECT id FROM users WHERE username = ?", (admin_u,), fetchone=True):
        db_exec(
            "INSERT INTO users (username, password_hash, role, full_name, created_at) VALUES (?, ?, ?, ?, ?)",
            (admin_u, generate_password_hash(admin_p), "admin", "Workshop Administrator", now)
        )
    if not db_exec("SELECT id FROM users WHERE username = ?", ("reception",), fetchone=True):
        db_exec(
            "INSERT INTO users (username, password_hash, role, full_name, created_at) VALUES (?, ?, ?, ?, ?)",
            ("reception", generate_password_hash("hello@123"), "reception", "Front Desk Reception", now)
        )
    if not db_exec("SELECT id FROM users WHERE username = ?", ("driver",), fetchone=True):
        db_exec(
            "INSERT INTO users (username, password_hash, role, full_name, created_at) VALUES (?, ?, ?, ?, ?)",
            ("driver", generate_password_hash("driver@123"), "driver", "Yard Inspection Driver", now)
        )

init_db()

def role_required(*roles):
    def wrapper(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not session.get("user_id"):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Unauthorized"}), 401
                return redirect(url_for("login_page"))
            if roles and session.get("role") not in roles and session.get("role") != "admin":
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Forbidden"}), 403
                return redirect(url_for("home"))
            return f(*args, **kwargs)
        return decorated
    return wrapper

def prepare_image(file_storage, max_size=(850, 850)):
    img = Image.open(file_storage)
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail(max_size)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    img.close()
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")

def clean_json_text(text):
    t = text.strip()
    if t.startswith("```"):
        lines = t.splitlines()
        if len(lines) >= 3:
            t = "\n".join(lines[1:-1]).strip()
    return t

def log_ai(stage, actor, checkin_id, status, summary, raw_output=""):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db_exec(
        "INSERT INTO ai_logs (stage, actor, checkin_id, model_used, status, summary, raw_output, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (stage, actor, checkin_id, "gemini-3.5-flash-lite", status, summary, raw_output[:4000], now)
    )
    @app.route("/")
def home():
    role = session.get("role")
    if role == "admin":
        return redirect("/admin")
    if role == "reception":
        return redirect("/reception")
    if role == "driver":
        return redirect("/driver")
    return redirect("/login")

@app.route("/login")
def login_page():
    return send_file("login.html")

@app.route("/admin")
@role_required("admin")
def admin_page():
    return send_file("admin.html")

@app.route("/reception")
@role_required("reception")
def reception_page():
    return send_file("reception.html")

@app.route("/driver")
@role_required("driver")
def driver_page():
    return send_file("driver.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    user = db_exec("SELECT * FROM users WHERE username = ?", (username,), fetchone=True)
    if user and check_password_hash(user["password_hash"], password):
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["full_name"] = user["full_name"]
        session["role"] = user["role"]
        dest = {"admin": "/admin", "reception": "/reception", "driver": "/driver"}.get(user["role"], "/")
        return jsonify({"ok": True, "redirect": dest})
    return jsonify({"ok": False, "error": "Invalid username or password"}), 401

@app.route("/api/reception/scan-mulkiya", methods=["POST"])
@role_required("reception")
def scan_mulkiya():
    actor = session.get("username", "reception")
    try:
        mulkiya_part = prepare_image(request.files["mulkiya"])
        prompt = (
            "You are a UAE automotive workshop reception AI. Read this UAE Mulkiya.\n"
            "Extract into strict JSON with keys:\n"
            '- emirate: string (e.g. "ABU DHABI", "DUBAI")\n'
            '- plate_code: string (e.g. "2", "22", "A")\n'
            '- plate_number: string (numeric plate number)\n'
            "- mulkiya_plate: string (full plate text)\n"
            "- vin_chassis: string (17-character VIN)\n"
            "- owner_name: string (owner full name in English)\n"
            "- car_make_model: string (make, model, year, color)\n"
            '- engine_type: string (e.g. "Petrol", "Hybrid", "Electric", "Diesel")\n'
            "- expiry_date: string (registration expiry date)\n"
            "Return ONLY raw JSON, no markdown."
        )
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, mulkiya_part]
        )
        clean = clean_json_text(resp.text)
        data = json.loads(clean)
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        db_exec("""
            INSERT INTO checkins (
                status, owner_name, emirate, plate_code, plate_number, mulkiya_plate,
                vin_chassis, car_make_model, engine_type, expiry_date, reception_user, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "WAITING_DRIVER", data.get("owner_name"), data.get("emirate"), data.get("plate_code"),
            data.get("plate_number"), data.get("mulkiya_plate"), data.get("vin_chassis"),
            data.get("car_make_model"), data.get("engine_type", "Petrol"), data.get("expiry_date"),
            actor, now, now
        ))
        latest = db_exec("SELECT * FROM checkins ORDER BY id DESC LIMIT 1", fetchone=True)
        log_ai("MULKIYA_CRM", actor, latest["id"], "SUCCESS", f"Scanned Mulkiya {data.get('mulkiya_plate')}", clean)
        return jsonify({"ok": True, "checkin": latest})
    except Exception as e:
        log_ai("MULKIYA_CRM", actor, None, "ERROR", str(e))
        return jsonify({"error": str(e)}), 500

@app.route("/api/driver/inspect/<int:checkin_id>", methods=["POST"])
@role_required("driver")
def driver_inspect(checkin_id):
    actor = session.get("username", "driver")
    try:
        checkin = db_exec("SELECT * FROM checkins WHERE id = ?", (checkin_id,), fetchone=True)
        if not checkin:
            return jsonify({"error": "Vehicle check-in not found"}), 404

        contents = []
        labels = []
        angles = [
            ("front", "Front exterior showing license plate and bumper"),
            ("back", "Rear exterior and bumper"),
            ("left", "Left side body panels"),
            ("right", "Right side body panels"),
            ("cluster", "Dashboard odometer and fuel gauge cluster")
        ]
        for key, desc in angles:
            if key in request.files and request.files[key].filename:
                contents.append(prepare_image(request.files[key]))
                labels.append(f"Image {len(contents)}: {desc}")

        prompt = (
            f"You are a UAE workshop inspection AI. Registered Mulkiya plate is {checkin['mulkiya_plate']}.\n"
            f"Analyze these {len(contents)} photos:\n" + "\n".join(labels) + "\n\n"
            "Extract into strict JSON:\n"
            "- car_plate: string (plate read from exterior)\n"
            "- plate_match: boolean (true if exterior plate matches Mulkiya plate)\n"
            "- odometer_km: string (mileage formatted with commas)\n"
            "- fuel_level: string (fuel estimate e.g. 50%, 3/4, Full)\n"
            "- warning_lights: list of strings (any active warning lights)\n"
            '- exterior_condition: string (scratches/dents or "Clean")\n'
            "Return ONLY raw JSON, no markdown."
        )
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt] + contents
        )
        clean = clean_json_text(resp.text)
        data = json.loads(clean)
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        warnings_list = data.get("warning_lights") or []
        warnings_str = ", ".join(warnings_list) if warnings_list else "None"
        db_exec("""
            UPDATE checkins SET
                status = ?, car_plate = ?, plate_match = ?, odometer_km = ?,
                fuel_level = ?, warning_lights = ?, exterior_condition = ?,
                driver_user = ?, updated_at = ?
            WHERE id = ?
        """, (
            "READY_FOR_JOBCARD", data.get("car_plate"), 1 if data.get("plate_match") else 0,
            data.get("odometer_km"), data.get("fuel_level"), warnings_str,
            data.get("exterior_condition", "Clean"), actor, now, checkin_id
        ))
        updated = db_exec("SELECT * FROM checkins WHERE id = ?", (checkin_id,), fetchone=True)
        log_ai("DRIVER_INSPECTION", actor, checkin_id, "SUCCESS", f"Inspected {checkin['mulkiya_plate']}", clean)
        return jsonify({"ok": True, "checkin": updated})
    except Exception as e:
        log_ai("DRIVER_INSPECTION", actor, checkin_id, "ERROR", str(e))
        return jsonify({"error": str(e)}), 500

@app.route("/api/checkins")
@role_required("admin", "reception", "driver")
def list_checkins():
    rows = db_exec("SELECT * FROM checkins ORDER BY id DESC LIMIT 40", fetchall=True)
    return jsonify({"checkins": rows})

@app.route("/api/checkins/<int:checkin_id>/complete", methods=["POST"])
@role_required("reception")
def complete_jobcard(checkin_id):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    db_exec("UPDATE checkins SET status = ?, updated_at = ? WHERE id = ?", ("JOB_CARD_ISSUED", now, checkin_id))
    return jsonify({"ok": True})

@app.route("/api/admin/overview")
@role_required("admin")
def admin_overview():
    users = db_exec("SELECT id, username, role, full_name, created_at FROM users ORDER BY id ASC", fetchall=True)
    checkins = db_exec("SELECT * FROM checkins ORDER BY id DESC LIMIT 50", fetchall=True)
    logs = db_exec("SELECT * FROM ai_logs ORDER BY id DESC LIMIT 60", fetchall=True)
    return jsonify({"users": users, "checkins": checkins, "logs": logs})

@app.route("/api/admin/users", methods=["POST"])
@role_required("admin")
def admin_create_user():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip().lower()
    password = data.get("password", "").strip()
    role = data.get("role", "driver").strip()
    full_name = data.get("full_name", "").strip() or username.title()
    if not username or not password or role not in ("admin", "reception", "driver"):
        return jsonify({"error": "Invalid user fields"}), 400
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        db_exec(
            "INSERT INTO users (username, password_hash, role, full_name, created_at) VALUES (?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), role, full_name, now)
        )
        return jsonify({"ok": True})
    except Exception:
        return jsonify({"error": "Username already exists"}), 400

@app.route("/api/admin/users/<int:user_id>", methods=["DELETE"])
@role_required("admin")
def admin_delete_user(user_id):
    if user_id == session.get("user_id"):
        return jsonify({"error": "Cannot delete your own admin account"}), 400
    db_exec("DELETE FROM users WHERE id = ?", (user_id,))
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))

