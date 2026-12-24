"""Authentication blueprint — login (password), signup (OTP verify), set-password, logout."""
from __future__ import annotations

import json
import logging
import os
import random
import sys
import time

from flask import (Blueprint, flash, jsonify, redirect,
                   render_template, request, session, url_for)

import extensions as ext
from services.email_service import send_otp_email
from helpers import _sanitize_sales_key
import services.rbac_service as rbac

logger = logging.getLogger("apex")
auth_bp = Blueprint("auth", __name__)

_REDIS_EXPIRY = int(os.getenv("REDIS_EXPIRY", "86400"))


# ── Login (email + password) ─────────────────────────────────────────────────

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if "user" in session and session.get("user_type") in ("authenticated", "guest"):
        return redirect(url_for("home.index"))

    if request.method == "POST":
        login_type = request.form.get("login_type", "password")

        if login_type == "guest":
            import uuid
            guest_token = uuid.uuid4().hex[:10]
            session.permanent = False
            session["user"] = "guest"
            session["user_type"] = "guest"
            session["sales_guest_token"] = guest_token
            session["sales_tenant_id"] = f"guest-{guest_token}"
            session["sales_workspace_label"] = f"Guest workspace {guest_token[:6]}"
            session["sales_role"] = "guest"
            return redirect(url_for("home.index"))

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("login.html")

        ok, msg, user = rbac.authenticate(email, password)
        if not ok:
            flash(msg, "danger")
            return render_template("login.html")

        _start_session(user)
        flash("Login successful!", "success")
        return redirect(url_for("home.index"))

    return render_template("login.html")


def _start_session(user) -> None:
    """Populate Flask session from an approved UserRecord."""
    session.permanent = False
    session["user"] = user.email
    session["user_type"] = "authenticated"
    session["sales_tenant_id"] = f"user-{_sanitize_sales_key(user.email)}"
    session["sales_workspace_label"] = user.name or user.email
    session["sales_role"] = user.role
    session["user_name"] = user.name
    session["user_dept"] = user.department

    cached = ext.redis_client.get(user.email)
    if cached:
        try:
            parsed = json.loads(cached)
            desig = parsed.get("DESIGNATIONNAME", [])
            if desig:
                session["designation"] = desig[0]
        except Exception:
            pass

    try:
        from services.user_service import start_authenticated_user_bootstrap
        start_authenticated_user_bootstrap(user.email)
    except Exception:
        pass


# ── Logout ────────────────────────────────────────────────────────────────────

@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


# ── Signup flow ───────────────────────────────────────────────────────────────

@auth_bp.route("/signup", methods=["GET"])
def signup():
    return render_template("signup.html")


@auth_bp.route("/signup/send-otp", methods=["POST"])
def signup_send_otp():
    data = request.get_json() or {}
    email = data.get("email", "").strip().lower()
    if not email:
        return jsonify({"success": False, "message": "Email is required."})

    last_sent = session.get("signup_otp_last_sent", 0)
    if time.time() - last_sent < 60:
        remaining = int(60 - (time.time() - last_sent))
        return jsonify({"success": False, "message": f"Wait {remaining}s before resending."})

    existing = rbac.get_user(email)
    if existing:
        if existing.status == "active":
            return jsonify({"success": False, "message": "Account exists. Please log in."})
        if existing.status == "pending":
            return jsonify({"success": False, "message": "You already have a pending approval request."})
        if existing.status == "rejected":
            return jsonify({"success": False, "message": "Your request was rejected. Contact admin."})

    otp = str(random.randint(100000, 999999))
    session["signup_otp"] = otp
    session["signup_otp_email"] = email
    session["signup_otp_time"] = time.time()
    session["signup_otp_last_sent"] = time.time()

    emailed = send_otp_email(email, otp, purpose="signup")
    if os.getenv("FLASK_DEBUG", "false").lower() == "true":
        print(f"  [SIGNUP OTP] {email}: {otp}  (emailed={emailed})", file=sys.stderr, flush=True)
    msg = "OTP sent to your email." if emailed else "OTP generated (email not configured — check terminal)."
    return jsonify({"success": True, "message": msg})


@auth_bp.route("/signup/verify", methods=["POST"])
def signup_verify():
    data = request.get_json() or {}
    email = data.get("email", "").strip().lower()
    otp = data.get("otp", "").strip()
    name = data.get("name", "").strip()
    department = data.get("department", "").strip()

    stored_otp = session.get("signup_otp")
    stored_email = session.get("signup_otp_email")
    otp_time = session.get("signup_otp_time", 0)

    if not all([stored_otp, stored_email, otp_time]):
        return jsonify({"success": False, "message": "No OTP session found. Please restart."})
    if email != stored_email:
        return jsonify({"success": False, "message": "Email mismatch."})
    if time.time() - otp_time > 300:
        return jsonify({"success": False, "message": "OTP expired. Please request a new one."})
    if otp != stored_otp:
        return jsonify({"success": False, "message": "Incorrect OTP."})
    if not name:
        return jsonify({"success": False, "message": "Name is required."})

    for k in ("signup_otp", "signup_otp_email", "signup_otp_time", "signup_otp_last_sent"):
        session.pop(k, None)

    ok, msg = rbac.create_user(email, name, department)
    if ok:
        requested_brands = data.get("requested_brands", [])
        if requested_brands:
            user = rbac.get_user(email)
            if user:
                rbac.save_requested_brands(user.id, requested_brands)
    return jsonify({"success": ok, "message": msg})


@auth_bp.route("/signup/brands")
def signup_brands():
    """Public endpoint — returns brand list for signup form."""
    from data.master_data import brands_as_options
    return jsonify(brands_as_options())


# ── Set-password (after admin approval) ──────────────────────────────────────

@auth_bp.route("/set-password/<token>", methods=["GET"])
def set_password_page(token: str):
    import time
    record = rbac.get_user_by_set_password_token(token)
    if not record:
        return render_template("set_password.html", token=token, expired=True, user_name="")
    expired = time.time() > (record.get("set_password_token_expiry") or 0)
    return render_template("set_password.html", token=token, expired=expired, user_name=record.get("name", ""))


@auth_bp.route("/set-password/<token>", methods=["POST"])
def set_password_submit(token: str):
    data = request.get_json() or {}
    password = data.get("password", "")
    confirm = data.get("confirm", "")
    if not password or len(password) < 8:
        return jsonify({"success": False, "message": "Password must be at least 8 characters."})
    if password != confirm:
        return jsonify({"success": False, "message": "Passwords do not match."})
    ok, msg = rbac.set_password_via_token(token, password)
    if ok:
        session.clear()
    return jsonify({"success": ok, "message": msg})


# ── OTP send (legacy compat + internal use) ───────────────────────────────────

@auth_bp.route("/send_otp", methods=["POST"])
def send_otp():
    data = request.get_json() or {}
    email = data.get("email", "").strip()
    if not email:
        return jsonify({"success": False, "message": "Email is required"})
    last_sent = session.get("otp_last_sent", 0)
    if time.time() - last_sent < 60:
        remaining = int(60 - (time.time() - last_sent))
        return jsonify({"success": False, "message": f"Wait {remaining}s before resending OTP."})
    otp = str(random.randint(100000, 999999))
    session["otp"] = otp
    session["otp_time"] = time.time()
    session["otp_email"] = email
    session["otp_last_sent"] = time.time()
    emailed = send_otp_email(email, otp, purpose="login")
    logger.info("[OTP] Sent to %s (emailed=%s)", email, emailed)
    if os.getenv("FLASK_DEBUG", "false").lower() == "true":
        print(f"  [AUTH OTP] {email}: {otp}  (emailed={emailed})", file=sys.stderr, flush=True)
    msg = "OTP sent to your email." if emailed else "OTP generated (email not configured — check terminal)."
    return jsonify({"success": True, "message": msg})


# ── Current user permissions API (for frontend dynamic show/hide) ─────────────

@auth_bp.route("/api/me/permissions")
def me_permissions():
    email = session.get("user")
    if not email or session.get("user_type") != "authenticated":
        return jsonify({"permissions": [], "role": "guest"})
    perms = rbac.get_user_effective_permissions(email)
    return jsonify({"permissions": perms, "role": session.get("sales_role", "employee"), "email": email})


@auth_bp.route("/api/me")
def me():
    email = session.get("user")
    if not email:
        return jsonify({"error": "Not authenticated"}), 401
    user = rbac.get_user(email)
    if not user:
        return jsonify({"email": email, "full_name": email, "role": session.get("sales_role", "employee")})
    return jsonify({
        "email": user.email,
        "full_name": user.name,
        "role": user.role,
        "department": user.department,
        "status": user.status,
    })


# ── Misc ──────────────────────────────────────────────────────────────────────

@auth_bp.route("/get_kpi")
def get_kpi():
    email = session.get("user")
    if not email or session.get("user_type") != "authenticated":
        return jsonify({})
    try:
        from cells import fetch_cells_data
        from services.user_service import get_jwt_token, get_user_company_data, get_user_where_clause
        data = ext.redis_client.get(f"kpi:{email}")
        if data:
            try:
                _c = json.loads(data)
                _has_data = any(isinstance(v, (int, float)) and v != 0 for v in _c.values())
                if not _has_data:
                    data = None  # bypass stale all-zero cache
            except Exception:
                data = None
        if not data:
            user_data = ext.redis_client.get(email)
            if not user_data:
                jwt_token = get_jwt_token(email)
                user_data_dict = get_user_company_data(email, jwt_token=jwt_token)
                ext.redis_client.set(email, json.dumps(user_data_dict), ex=_REDIS_EXPIRY)
            external_where = get_user_where_clause(email)
            kpi_data = fetch_cells_data(email, external_where=external_where)
            ext.redis_client.set(f"kpi:{email}", json.dumps(kpi_data), ex=_REDIS_EXPIRY)
            data = json.dumps(kpi_data)
        return jsonify(json.loads(data))
    except Exception as exc:
        logger.error("[KPI] Failed for %s: %s", email, exc)
        return jsonify({})


@auth_bp.route("/get_user_details")
def get_user_details():
    if not session.get("user") or session.get("user_type") != "authenticated":
        return jsonify({"error": "Unauthorized"}), 401
    email = request.args.get("email")
    if session.get("sales_role") not in ("admin",) and email != session.get("user"):
        return jsonify({"error": "Forbidden"}), 403
    if not email:
        return jsonify({"error": "Missing email"}), 400
    data = ext.redis_client.get(email)
    if not data:
        return jsonify({"error": "No data found"}), 404
    try:
        return jsonify(json.loads(data))
    except json.JSONDecodeError:
        return jsonify({"raw": str(data)})


@auth_bp.route("/get_source_settings")
def get_source_settings():
    user_email = session.get("user")
    if not user_email:
        return jsonify({"dashboard": False})
    try:
        return jsonify(json.loads(ext.redis_client.get(f"src:{user_email}") or "{}"))
    except Exception:
        return jsonify({"dashboard": False})
