"""Admin blueprint — user management, permissions, audit log, system health."""
from __future__ import annotations

import logging
import os
import time

from flask import Blueprint, jsonify, render_template, request, session

from services.rbac_decorators import admin_required, login_required
import services.rbac_service as rbac
from services.email_service import send_set_password_email, send_rejection_email

logger = logging.getLogger("apex.admin")
admin_bp = Blueprint("admin", __name__)


# ── UI ────────────────────────────────────────────────────────────────────────

@admin_bp.route("/")
@login_required
@admin_required
def index():
    return render_template("admin/index.html")


# ── User listing ───────────────────────────────────────────────────────────────

@admin_bp.route("/users")
@login_required
@admin_required
def api_users():
    status = request.args.get("status", "")
    users = rbac.get_all_users(status=status)
    return jsonify({"users": [_user_dict(u) for u in users]})


@admin_bp.route("/users/pending")
@login_required
@admin_required
def api_pending():
    users = rbac.get_all_users(status="pending")
    result = []
    for u in users:
        d = _user_dict(u)
        d["requested_brands"] = rbac.get_requested_brands(u.id)
        result.append(d)
    return jsonify({"users": result})


@admin_bp.route("/users/<int:user_id>")
@login_required
@admin_required
def api_user_detail(user_id: int):
    user = rbac.get_user_by_id(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404
    d = _user_dict(user)
    d["permissions"] = rbac.get_user_permissions(user_id)
    return jsonify(d)


# ── User actions ───────────────────────────────────────────────────────────────

@admin_bp.route("/users/<int:user_id>/approve", methods=["POST"])
@login_required
@admin_required
def api_approve(user_id: int):
    body = request.get_json() or {}
    permissions = body.get("permissions", [])
    admin_email = session.get("user", "admin")
    ok, msg, token = rbac.approve_user(user_id, admin_email, permissions)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400
    set_pw_url = (request.host_url.rstrip("/") + f"/auth/set-password/{token}") if token else None
    if set_pw_url and token:
        user = rbac.get_user_by_id(user_id)
        if user:
            send_set_password_email(user.email, user.name, set_pw_url)
    return jsonify({"success": True, "message": msg, "set_password_url": set_pw_url})


@admin_bp.route("/users/<int:user_id>/reject", methods=["POST"])
@login_required
@admin_required
def api_reject(user_id: int):
    body = request.get_json() or {}
    reason = body.get("reason", "")
    admin_email = session.get("user", "admin")
    user = rbac.get_user_by_id(user_id)
    ok, msg = rbac.reject_user(user_id, admin_email, reason)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400
    if user:
        send_rejection_email(user.email, user.name, reason)
    return jsonify({"success": True, "message": msg})


@admin_bp.route("/users/<int:user_id>/deactivate", methods=["POST"])
@login_required
@admin_required
def api_deactivate(user_id: int):
    user = rbac.get_user_by_id(user_id)
    if not user:
        return jsonify({"success": False, "error": "User not found"}), 404
    if user.email == "admin@rptechindia.com":
        return jsonify({"success": False, "error": "Cannot deactivate the root admin"}), 400
    ok = rbac.set_user_status(user_id, "inactive", session.get("user", "admin"))
    return jsonify({"success": ok})


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@login_required
@admin_required
def api_change_role(user_id: int):
    body = request.get_json() or {}
    new_role = body.get("role", "")
    if new_role not in ("admin", "manager", "employee"):
        return jsonify({"success": False, "error": "Invalid role"}), 400
    user = rbac.get_user_by_id(user_id)
    if not user:
        return jsonify({"success": False, "error": "User not found"}), 404
    if user.email == "admin@rptechindia.com":
        return jsonify({"success": False, "error": "Cannot change root admin role"}), 400
    ok = rbac.set_user_role(user_id, new_role, session.get("user", "admin"))
    return jsonify({"success": ok, "message": f"Role changed to {new_role}" if ok else "Update failed"})


@admin_bp.route("/users/<int:user_id>/resend-setup", methods=["POST"])
@login_required
@admin_required
def api_resend_setup(user_id: int):
    admin_email = session.get("user", "admin")
    ok, msg, token = rbac.resend_set_password_token(user_id, admin_email)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400
    user = rbac.get_user_by_id(user_id)
    if user:
        send_set_password_email(user.email, user.name, request.host_url.rstrip("/") + f"/auth/set-password/{token}")
    return jsonify({"success": True, "message": f"Setup email resent to {user.email if user else user_id}"})


@admin_bp.route("/users/create", methods=["POST"])
@login_required
@admin_required
def api_create_user():
    body = request.get_json() or {}
    full_name  = (body.get("full_name")  or "").strip()
    email      = (body.get("email")      or "").strip().lower()
    department = (body.get("department") or "").strip()
    role       = body.get("role", "employee")

    if not full_name or not email:
        return jsonify({"success": False, "error": "Name and email are required"}), 400
    if role not in ("admin", "manager", "employee"):
        return jsonify({"success": False, "error": "Invalid role"}), 400

    ok, msg, token = rbac.create_user_by_admin(
        email=email, full_name=full_name,
        department=department, role=role,
        admin_email=session.get("user", "admin"),
    )
    if not ok:
        return jsonify({"success": False, "error": msg}), 400
    set_pw_url = (request.host_url.rstrip("/") + f"/auth/set-password/{token}") if token else None
    if set_pw_url:
        send_set_password_email(email, full_name, set_pw_url)
    return jsonify({"success": True, "message": msg, "set_password_url": set_pw_url})


# ── Permission management ──────────────────────────────────────────────────────

@admin_bp.route("/users/<int:user_id>/permissions", methods=["GET"])
@login_required
@admin_required
def api_get_permissions(user_id: int):
    user = rbac.get_user_by_id(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404
    perms = rbac.get_user_permissions(user_id)
    effective = rbac.get_user_effective_permissions(user.email)
    return jsonify({"permissions": perms, "effective": effective})


@admin_bp.route("/users/<int:user_id>/permissions", methods=["POST"])
@login_required
@admin_required
def api_assign_permissions(user_id: int):
    body = request.get_json() or {}
    permissions = body.get("permissions", [])
    count = rbac.assign_permissions(user_id, permissions, session.get("user", "admin"))
    return jsonify({"success": True, "assigned": count, "permissions": permissions})


@admin_bp.route("/users/<int:user_id>/permissions/<path:perm_name>", methods=["DELETE"])
@login_required
@admin_required
def api_revoke_permission(user_id: int, perm_name: str):
    ok = rbac.revoke_permission(user_id, perm_name, session.get("user", "admin"))
    if not ok:
        return jsonify({"error": "Permission not found"}), 404
    return jsonify({"success": True, "revoked": perm_name})


# ── Permission catalog ────────────────────────────────────────────────────────

@admin_bp.route("/permissions")
@login_required
@admin_required
def api_permissions():
    all_perms = [
        {"name": name, "module": module, "action": action, "description": ""}
        for name, module, action in rbac.DEFAULT_PERMISSIONS
    ]
    return jsonify({"permissions": all_perms})


# ── Audit log ─────────────────────────────────────────────────────────────────

@admin_bp.route("/audit")
@login_required
@admin_required
def api_audit():
    limit = min(int(request.args.get("limit", 100)), 500)
    logs = rbac.get_audit_log(limit=limit)
    return jsonify({"logs": [
        {
            "action":       r.get("action"),
            "performed_by": r.get("actor_email"),
            "target_user":  r.get("target_email"),
            "details":      r.get("detail"),
            "created_at":   r.get("created_at"),
        }
        for r in logs
    ]})


# ── System health ─────────────────────────────────────────────────────────────

@admin_bp.route("/system/health")
@login_required
@admin_required
def api_system_health():
    import extensions as ext

    # RBAC stats
    try:
        all_users = rbac.get_all_users()
        rbac_stats = {
            "total_users":       len(all_users),
            "active_users":      sum(1 for u in all_users if u.status == "active"),
            "pending_users":     sum(1 for u in all_users if u.status == "pending"),
            "admin_count":       sum(1 for u in all_users if u.role == "admin"),
            "total_permissions": len(rbac.get_all_permissions()),
        }
        audit = rbac.get_audit_log(limit=1)
        rbac_stats["last_audit"] = _fmt_ts(audit[0].get("created_at")) if audit else None
    except Exception as e:
        rbac_stats = {"error": str(e)}

    checks = {
        "redis":    "ok" if (ext.redis_client and ext.redis_client.enabled) else "fallback",
        "duckdb":   "ok" if ext.sales_context_factory else "not_initialized",
        "ml":       "ok" if ext.ml_service else "not_initialized",
        "sap_hana": "configured" if os.getenv("HANA_HOST") else "not_configured",
    }

    return jsonify({
        "status": "ok",
        "rbac": rbac_stats,
        "checks": checks,
        "db_path": getattr(ext, "_rbac_db_path", "—"),
        "timestamp": time.time(),
        "smtp": {
            "host":       os.getenv("SMTP_HOST", ""),
            "port":       os.getenv("SMTP_PORT", "587"),
            "from_addr":  os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "")),
            "user":       os.getenv("SMTP_USER", ""),
            "configured": bool(os.getenv("SMTP_HOST")),
        },
        "app_base_url": os.getenv("APP_BASE_URL", ""),
    })


@admin_bp.route("/system/test-email", methods=["POST"])
@login_required
@admin_required
def api_test_email():
    """Send a test email to verify SMTP config. Body: {to: 'email@example.com'}"""
    body = request.get_json() or {}
    to = body.get("to") or session.get("user", "")
    if not to:
        return jsonify({"success": False, "error": "No recipient"}), 400
    from services.email_service import send_email
    ok = send_email(
        to=to,
        subject="[Apex] SMTP test email",
        html_body="<p>SMTP is configured correctly. Apex emails will work.</p>",
        text_body="SMTP is configured correctly. Apex emails will work.",
    )
    return jsonify({"success": ok, "sent_to": to, "smtp_host": os.getenv("SMTP_HOST", "not set")})


# ── Brand management ─────────────────────────────────────────────────────────────

@admin_bp.route("/users/<int:user_id>/brands", methods=["GET"])
@login_required
@admin_required
def api_get_brands(user_id: int):
    user = rbac.get_user_by_id(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({
        "assigned": rbac.get_user_brands(user_id),
        "requested": rbac.get_requested_brands(user_id),
    })


@admin_bp.route("/users/<int:user_id>/brands", methods=["POST"])
@login_required
@admin_required
def api_assign_brands(user_id: int):
    body = request.get_json() or {}
    brand_codes = body.get("brands", [])
    admin_email = session.get("user", "admin")
    rbac.assign_brands(user_id, brand_codes, admin_email)
    return jsonify({"success": True, "assigned": brand_codes})


@admin_bp.route("/notifications/count")
@login_required
@admin_required
def api_notifications_count():
    pending = rbac.get_all_users(status="pending")
    return jsonify({"unread_count": len(pending)})


# ── Helpers ───────────────────────────────────────────────────────────────────

def _user_dict(u) -> dict:
    return {
        "id":           u.id,
        "email":        u.email,
        "full_name":    getattr(u, "full_name", getattr(u, "name", "")),
        "department":   getattr(u, "department", ""),
        "role":         u.role,
        "status":       u.status,
        "approved_by":  getattr(u, "approved_by", None),
        "has_password": getattr(u, "has_password", False),
        "created_at":   getattr(u, "created_at", None),
        "approved_at":  getattr(u, "approved_at", None),
    }


def _fmt_ts(ts) -> str:
    if not ts:
        return ""
    import datetime
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.fromtimestamp(float(ts), tz=ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M")
    except Exception:
        return str(ts)
