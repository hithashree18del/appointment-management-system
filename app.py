import os
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'patient',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    specialty TEXT NOT NULL,
    experience INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    appointment_date TEXT NOT NULL,
    appointment_time TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'Booked',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

DOCTORS = [
    ("Dr. Sarah Johnson", "Cardiologist", 12),
    ("Dr. Michael Chen", "General Physician", 8),
    ("Dr. Priya Sharma", "Dermatologist", 10),
    ("Dr. James Wilson", "Orthopedic Surgeon", 15),
    ("Dr. Emily Davis", "Pediatrician", 9),
    ("Dr. Robert Brown", "Neurologist", 14),
]

TIME_SLOTS = [f"{h:02d}:{m:02d}" for h in range(9, 17) for m in (0, 30)]


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(config)
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)

    # ---------- database helpers ----------
    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db():
        with app.app_context():
            db = get_db()
            db.executescript(SCHEMA)
            if db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0:
                db.executemany(
                    "INSERT INTO doctors (name, specialty, experience) VALUES (?, ?, ?)",
                    DOCTORS)
            admin = db.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()
            if admin is None:
                db.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
                    ("Administrator", app.config["ADMIN_EMAIL"],
                     generate_password_hash(app.config["ADMIN_PASSWORD"])))
            db.commit()

    init_db()

    # ---------- auth helpers ----------
    @app.before_request
    def load_user():
        uid = session.get("user_id")
        g.user = None
        if uid is not None:
            g.user = get_db().execute(
                "SELECT id, name, email, role FROM users WHERE id = ?", (uid,)).fetchone()
            if g.user is None:
                session.clear()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))
            if g.user["role"] != "admin":
                flash("Admin access only.", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped

    # ---------- public routes ----------
    @app.route("/")
    def index():
        doctors = get_db().execute("SELECT * FROM doctors").fetchall()
        return render_template("index.html", doctors=doctors)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            phone = request.form.get("phone", "").strip()
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")

            error = None
            if not name or not email or not password:
                error = "Name, email and password are required."
            elif "@" not in email:
                error = "Please enter a valid email address."
            elif len(password) < 6:
                error = "Password must be at least 6 characters."
            elif password != confirm:
                error = "Passwords do not match."

            if error is None:
                db = get_db()
                try:
                    db.execute(
                        "INSERT INTO users (name, email, phone, password_hash) VALUES (?, ?, ?, ?)",
                        (name, email, phone, generate_password_hash(password)))
                    db.commit()
                except sqlite3.IntegrityError:
                    error = "That email is already registered."
                else:
                    flash("Registration successful! Please log in.", "success")
                    return redirect(url_for("login"))
            flash(error, "danger")
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = get_db().execute(
                "SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                flash(f"Welcome back, {user['name']}!", "success")
                if user["role"] == "admin":
                    return redirect(url_for("admin"))
                return redirect(url_for("dashboard"))
            flash("Invalid email or password.", "danger")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        flash("You have been logged out.", "info")
        return redirect(url_for("index"))

    # ---------- patient routes ----------
    @app.route("/dashboard")
    @login_required
    def dashboard():
        if g.user["role"] == "admin":
            return redirect(url_for("admin"))
        db = get_db()
        today = date.today().isoformat()
        upcoming = db.execute(
            """SELECT a.*, d.name AS doctor_name, d.specialty
               FROM appointments a JOIN doctors d ON d.id = a.doctor_id
               WHERE a.user_id = ? AND a.status = 'Booked' AND a.appointment_date >= ?
               ORDER BY a.appointment_date, a.appointment_time""",
            (g.user["id"], today)).fetchall()
        total = db.execute("SELECT COUNT(*) FROM appointments WHERE user_id = ?",
                           (g.user["id"],)).fetchone()[0]
        cancelled = db.execute(
            "SELECT COUNT(*) FROM appointments WHERE user_id = ? AND status = 'Cancelled'",
            (g.user["id"],)).fetchone()[0]
        return render_template("dashboard.html", upcoming=upcoming,
                               total=total, cancelled=cancelled)

    @app.route("/book", methods=["GET", "POST"])
    @login_required
    def book():
        db = get_db()
        doctors = db.execute("SELECT * FROM doctors ORDER BY name").fetchall()
        today = date.today().isoformat()
        if request.method == "POST":
            doctor_id = request.form.get("doctor_id", "")
            appt_date = request.form.get("appointment_date", "")
            appt_time = request.form.get("appointment_time", "")
            reason = request.form.get("reason", "").strip()

            error = None
            doctor = db.execute("SELECT id FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
            try:
                parsed = datetime.strptime(appt_date, "%Y-%m-%d").date()
            except ValueError:
                parsed = None

            if doctor is None:
                error = "Please select a doctor."
            elif parsed is None:
                error = "Please choose a valid date."
            elif parsed < date.today():
                error = "You cannot book an appointment in the past."
            elif appt_time not in TIME_SLOTS:
                error = "Please choose a valid time slot."
            else:
                clash = db.execute(
                    """SELECT id FROM appointments
                       WHERE doctor_id = ? AND appointment_date = ?
                         AND appointment_time = ? AND status = 'Booked'""",
                    (doctor["id"], appt_date, appt_time)).fetchone()
                if clash:
                    error = "That slot is already booked. Please choose another time."

            if error is None:
                db.execute(
                    """INSERT INTO appointments
                       (user_id, doctor_id, appointment_date, appointment_time, reason)
                       VALUES (?, ?, ?, ?, ?)""",
                    (g.user["id"], doctor["id"], appt_date, appt_time, reason))
                db.commit()
                flash("Appointment booked successfully!", "success")
                return redirect(url_for("appointments"))
            flash(error, "danger")
        selected = request.args.get("doctor_id", "")
        return render_template("book.html", doctors=doctors, slots=TIME_SLOTS,
                               today=today, selected=selected)

    @app.route("/appointments")
    @login_required
    def appointments():
        rows = get_db().execute(
            """SELECT a.*, d.name AS doctor_name, d.specialty
               FROM appointments a JOIN doctors d ON d.id = a.doctor_id
               WHERE a.user_id = ?
               ORDER BY a.appointment_date DESC, a.appointment_time DESC""",
            (g.user["id"],)).fetchall()
        return render_template("appointments.html", appointments=rows)

    @app.route("/cancel/<int:appointment_id>", methods=["POST"])
    @login_required
    def cancel(appointment_id):
        db = get_db()
        appt = db.execute("SELECT * FROM appointments WHERE id = ?",
                          (appointment_id,)).fetchone()
        is_admin = g.user["role"] == "admin"
        if appt is None or (appt["user_id"] != g.user["id"] and not is_admin):
            flash("Appointment not found.", "danger")
        elif appt["status"] == "Cancelled":
            flash("That appointment is already cancelled.", "info")
        else:
            db.execute("UPDATE appointments SET status = 'Cancelled' WHERE id = ?",
                       (appointment_id,))
            db.commit()
            flash("Appointment cancelled.", "success")
        return redirect(url_for("admin") if is_admin else url_for("appointments"))

    # ---------- admin ----------
    @app.route("/admin")
    @admin_required
    def admin():
        db = get_db()
        rows = db.execute(
            """SELECT a.*, u.name AS patient_name, u.email AS patient_email,
                      d.name AS doctor_name, d.specialty
               FROM appointments a
               JOIN users u ON u.id = a.user_id
               JOIN doctors d ON d.id = a.doctor_id
               ORDER BY a.appointment_date DESC, a.appointment_time DESC""").fetchall()
        stats = {
            "patients": db.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'patient'").fetchone()[0],
            "doctors": db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0],
            "booked": db.execute(
                "SELECT COUNT(*) FROM appointments WHERE status = 'Booked'").fetchone()[0],
            "cancelled": db.execute(
                "SELECT COUNT(*) FROM appointments WHERE status = 'Cancelled'").fetchone()[0],
        }
        return render_template("admin.html", appointments=rows, stats=stats)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG", "1") == "1")
