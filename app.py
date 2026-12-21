import hmac
import os
import re
import time
from datetime import timedelta

import requests
from flask import Flask, jsonify, redirect, request, session

# Configure these in Vercel -> Settings -> Environment Variables:
#   SCRIPT_URL   : Your Google Apps Script Web App /exec URL
#   SCRIPT_TOKEN : Matching token stored in Apps Script -> Script Properties
#   SECRET_KEY   : Long random string for Flask session cookies
#   APP_PASSWORD : Login password (optional; leave blank to disable login)
SCRIPT_URL = os.environ.get("https://script.google.com/macros/s/AKfycbwlg_mCIdW-pDSwbCYd5Rl0NZirsmtKq01JAGMQPJSvu9ZxmpeMWYhcsXGiLbuNNQIi/exec", "").strip()
SCRIPT_TOKEN = os.environ.get("SCRIPT_TOKEN", "").strip()
MONTH_RE = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{4}$")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "").strip() or os.urandom(32)
app.permanent_session_lifetime = timedelta(days=30)
app.config.update(
    SESSION_COOKIE_SECURE=os.environ.get("FLASK_DEBUG", "") != "1",
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
)


def password():
    return os.environ.get("APP_PASSWORD", "").strip()


def require_auth():
    if password() and not session.get("ok"):
        return jsonify(error="Log in first"), 401
    return None


def safe_month(value):
    m = str(value or "").strip()
    return m if MONTH_RE.match(m) else ""


def safe_float(value, default=0.0):
    try:
        v = float(value)
        return v if v == v and abs(v) != float("inf") else default
    except (TypeError, ValueError):
        return default


def sheet(action, **data):
    url = os.environ.get("SCRIPT_URL", "").strip() or SCRIPT_URL
    token = os.environ.get("SCRIPT_TOKEN", "").strip() or SCRIPT_TOKEN
    if not url or not token:
        raise RuntimeError("Set SCRIPT_URL and SCRIPT_TOKEN environment variables in Vercel.")
    r = requests.post(
        url,
        timeout=25,
        json={"token": token, "action": action, **data},
    )
    r.raise_for_status()
    try:
        out = r.json()
    except ValueError:
        raise RuntimeError(
            "Apps Script returned an invalid response. Check SCRIPT_URL and deployment access ('Anyone')."
        )
    if not out.get("ok"):
        raise RuntimeError(out.get("error") or "Unknown Apps Script error")
    return out


def handle_sheet(action, **data):
    try:
        return jsonify(sheet(action, **data))
    except Exception as e:
        app.logger.exception(e)
        msg = f"Sheet error: {e}" if isinstance(e, RuntimeError) else "Couldn't reach your sheet."
        return jsonify(error=msg), 502


@app.get("/")
def home():
    return redirect("/index.html")


@app.get("/api/health")
def health():
    return jsonify(
        ok=True,
        configured=bool(
            (os.environ.get("SCRIPT_URL", "").strip() or SCRIPT_URL)
            and (os.environ.get("SCRIPT_TOKEN", "").strip() or SCRIPT_TOKEN)
        ),
        authEnabled=bool(password()),
    )


@app.post("/api/login")
def login():
    pw = password()
    if not pw:
        session.permanent = True
        session["ok"] = True
        return jsonify(ok=True)
    given = str((request.get_json(silent=True) or {}).get("password", "")).strip()
    if not hmac.compare_digest(given.encode(), pw.encode()):
        time.sleep(2)
        return jsonify(error="Wrong password"), 401
    session.permanent = True
    session["ok"] = True
    return jsonify(ok=True)


@app.get("/api/data")
def load_month():
    err = require_auth()
    if err:
        return err
    raw_month = str(request.args.get("month", "")).strip()
    if raw_month and not MONTH_RE.match(raw_month):
        return jsonify(error="Invalid month format. Use MMM-YYYY (e.g. Dec-2026)."), 400
    return handle_sheet("load_month", month=raw_month)


@app.post("/api/transaction")
def add_transaction():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get("tx"), dict):
        return jsonify(error="Missing tx object."), 400
    return handle_sheet("add_transaction", tx=d["tx"], activeMonth=safe_month(d.get("activeMonth")))


@app.post("/api/commitment")
def add_commitment():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get("commitment"), dict):
        return jsonify(error="Missing commitment object."), 400
    return handle_sheet(
        "add_unique_commitment",
        commitment=d["commitment"],
        activeMonth=safe_month(d.get("activeMonth")),
    )


@app.post("/api/account")
def add_account():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    return handle_sheet(
        "add_account",
        name=str(d.get("name", "")).strip(),
        type=str(d.get("type", "Bank")).strip(),
        open=safe_float(d.get("open", 0)),
        activeMonth=safe_month(d.get("activeMonth")),
    )


@app.post("/api/budget")
def upsert_budget():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    return handle_sheet(
        "upsert_budget",
        cat=str(d.get("cat", "")).strip(),
        sub=str(d.get("sub", "")).strip(),
        amt=safe_float(d.get("amt", 0)),
        group=str(d.get("group", "Expense")).strip() or "Expense",
        activeMonth=safe_month(d.get("activeMonth")),
    )


@app.post("/api/annual")
def add_annual():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    return handle_sheet(
        "add_annual_commitment",
        cat=str(d.get("cat", "")).strip(),
        sub=str(d.get("sub", "")).strip(),
        amt=safe_float(d.get("amt", 0)),
        addToActiveMonth=bool(d.get("addToActiveMonth", True)),
        activeMonth=safe_month(d.get("activeMonth")),
    )


@app.post("/api/fund")
def add_fund():
    err = require_auth()
    if err:
        return err
    d = request.get_json(silent=True) or {}
    return handle_sheet(
        "add_fund",
        kind=str(d.get("kind", "Save")).strip(),
        name=str(d.get("name", "")).strip(),
        total=safe_float(d.get("total", 0)),
        bank=str(d.get("bank", "")).strip(),
        activeMonth=safe_month(d.get("activeMonth")),
    )
