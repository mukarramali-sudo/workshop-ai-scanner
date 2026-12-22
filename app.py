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

DATABASE_URL = os.environ.get("DATABASE_URL", "")
USE_PG = DATABASE_URL.startswith("postgres")

if USE_PG:
    import psycopg2
    import psycopg2.extras

def get_db():
    if USE_PG:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
        return conn
    conn = sqlite3.connect("workshop.db")
    conn.row_factory = sqlite3.Row
    return conn

def db_exec(query, params=(), fetchone=False, fetchall=False):
    conn = get_db()
    cur = conn.cursor()
    q = query.replace("?", "%s") if USE_PG else query
    cur.execute(q, params)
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
    id_col = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    db_exec(f"""
        CREATE TABLE IF NOT EXISTS users (
            id {id_col},
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            full_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    db_exec(f"""
        CREATE TABLE IF NOT EXISTS checkins (
            id {id_col},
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
    db_exec(f"""
        CREATE TABLE IF NOT EXISTS ai_logs (
            id {id_col},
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

    # Seed default Admin, Reception, and Driver accounts if empty
    admin_u = os.environ.get("ADMIN_USERNAME", "admin")
    admin_p = os.environ.get("ADMIN_PASSWORD", "admin@123")
    existing = db_exec("SELECT id FROM users WHERE username = ?", (admin_u,), fetchone=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not existing:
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
                    return jsonify({"error": "Forbidden for your role"}), 403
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

def log_ai(stage, actor, checkin_id, status, summary, raw_output=""):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db_exec(
        "INSERT INTO ai_logs (stage, actor, checkin_id, model_used, status, summary, raw_output, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (stage, actor, checkin_id, "gemini-3.5-flash-lite", status, summary, raw_output[:4000], now)
    )

# --- PAGE ROUTES ---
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

# --- AUTH API ---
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
    return jsonify({"ok": False, "error": "Invalid credentials"}), 401

@app.route("/api/me")
@role_required("admin", "reception", "driver")
def api_me():
    return jsonify({
        "username": session.get("username"),
        "full_name": session.get("full_name"),
        "role": session.get("role")
    })

# --- STEP 1: RECEPTION MULKIYA SCAN ---
@app.route("/api/reception/scan-mulkiya", methods=["POST"])
@role_required("reception")
def scan_mulkiya():
    actor = session.get("username", "reception")
    try:
        mulkiya_part = prepare_image(request.files["mulkiya"])
        prompt = """
        You are a UAE automotive workshop reception AI. Read this UAE Mulkiya (vehicle registration card).
        Extract into strict JSON:
        - emirate: string (e.g. "ABU DHABI", "DUBAI", "SHARJAH")
        - plate_code: string (e.g. "2", "22", "A")
        - plate_number: string (numeric plate number, e.g. "58659")
        - mulkiya_plate: string (full plate text)
        - vin_chassis: string (17-character VIN)
        - owner_name: string (owner full name in English)
        - car_make_model: string (make, model, year, color, e.g. "Ford Explorer · Grey")
        - engine_type: string (e.g. "Petrol", "Hybrid", "Electric", "Diesel")
        - expiry_date: string (registration expiry date)
        Return ONLY raw JSON, no markdown.
        """
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, mulkiya_part]
        )
        clean = resp.text.strip().removeprefix("```json").removesuffix("```").strip()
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
        log_ai("MULKIYA_CRM", actor, latest["id"], "SUCCESS", f"Scanned Mulkiya {data.get('mulkiya_plate')} for {data.get('owner_name')}", clean)
        return jsonify({"ok": True, "checkin": latest})
    except Exception as e:
        log_ai("MULKIYA_CRM", actor, None, "ERROR", str(e))
        return jsonify({"error": str(e)}), 500

# --- STEP 2: DRIVER 5-ANGLE CAMERA INSPECTION ---
@app.route("/api/driver/inspect/<int:checkin_id>", methods=["POST"])
@role_required("driver")
def driver_inspect(checkin_id):
