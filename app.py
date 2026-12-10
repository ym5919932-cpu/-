# -*- coding: utf-8 -*-
import hmac
import sqlite3
from datetime import datetime
from functools import wraps

import requests
from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)

import config

app = Flask(__name__)
app.secret_key = config.SECRET_KEY


# ---------- قاعدة البيانات ----------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(config.DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    con = g.pop("db", None)
    if con:
        con.close()


def init_db():
    con = sqlite3.connect(config.DB_PATH)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS applications(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, discord TEXT, age TEXT, about TEXT,
        status TEXT DEFAULT 'قيد المراجعة',
        decided_by TEXT, created TEXT);
    """)
    con.commit()
    con.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def notify(text):
    if not config.DISCORD_WEBHOOK:
        return
    try:
        requests.post(config.DISCORD_WEBHOOK, json={"content": text}, timeout=5)
    except Exception:
        pass


# ---------- الحماية ----------
def staff_required(f):
    @wraps(f)
    def wrapper(*a, **k):
        if not session.get("staff"):
            return redirect(url_for("login"))
        return f(*a, **k)
    return wrapper


@app.context_processor
def inject():
    return dict(site=config.SITE_NAME, staff_list=config.STAFF,
                me=config.STAFF.get(session.get("staff")),
                year=datetime.now().year,
                discord_invite=config.DISCORD_INVITE, howto_video=config.HOWTO_VIDEO)


# ---------- صفحات عامة ----------
@app.route("/")
def home():
    return render_template("home.html")


@app.route("/apply", methods=["GET", "POST"])
def apply():
    if request.method == "POST":
        f = request.form
        cur = db().execute(
            "INSERT INTO applications(name,discord,age,about,created) VALUES(?,?,?,?,?)",
            (f["name"].strip(), f["discord"].strip(), f["age"], f["about"].strip(), now()))
        db().commit()
        notify(f"📥 طلب تقديم جديد #{cur.lastrowid} في {config.SITE_NAME}\n"
               f"الاسم: {f['name']}\nديسكورد: {f['discord']}")
        return redirect(url_for("done", rid=cur.lastrowid))
    return render_template("apply.html")


@app.route("/howto")
def howto():
    return render_template("howto.html")


@app.route("/done/<int:rid>")
def done(rid):
    return render_template("done.html", rid=rid, invite=config.DISCORD_INVITE)


@app.route("/status", methods=["GET", "POST"])
def status():
    result = None
    if request.method == "POST":
        rid = request.form.get("id", "").strip()
        if rid.isdigit():
            result = db().execute("SELECT * FROM applications WHERE id=?", (rid,)).fetchone()
        if not result:
            flash("ما لقينا طلب بهذا الرقم ❌")
    return render_template("status.html", result=result, invite=config.DISCORD_INVITE)


# ---------- الإدارة ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = request.form.get("user", "")
        pw = request.form.get("password", "")
        s = config.STAFF.get(user)
        if s and hmac.compare_digest(s["password"], pw):
            session["staff"] = user
            return redirect(url_for("admin"))
        flash("بيانات الدخول غلط ❌")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/admin")
@staff_required
def admin():
    apps_ = db().execute("SELECT * FROM applications ORDER BY id DESC").fetchall()
    stats = {
        "apps": len(apps_),
        "pending": sum(1 for a in apps_ if a["status"] == "قيد المراجعة"),
        "accepted": sum(1 for a in apps_ if a["status"] == "مقبول"),
    }
    return render_template("admin.html", apps_=apps_, stats=stats)


@app.route("/decide/<kind>/<int:rid>", methods=["POST"])
@staff_required
def decide(kind, rid):
    if kind != "applications":
        return redirect(url_for("admin"))
    st = request.form["status"]
    who = config.STAFF[session["staff"]]["name"]
    db().execute(f"UPDATE {kind} SET status=?, decided_by=? WHERE id=?", (st, who, rid))
    db().commit()
    notify(f"✅ {who} غيّر حالة الطلب #{rid} (تقديم) إلى: {st}")
    return redirect(url_for("admin"))


@app.route("/delete/<kind>/<int:rid>", methods=["POST"])
@staff_required
def delete(kind, rid):
    if kind == "applications" and session["staff"] == "abu_barq":
        db().execute(f"DELETE FROM {kind} WHERE id=?", (rid,))
        db().commit()
    else:
        flash("الحذف للحاكم فقط")
    return redirect(url_for("admin"))


init_db()

if __name__ == "__main__":
   app.run(host="0.0.0.0", port=5000, debug=False)
