"""RPTech × Quantum — Service Ticket System blueprint.

In-memory + JSON-file persistence. No auth required for now; role is
selected via the tab bar in the template.
"""
import json
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")

from flask import Blueprint, jsonify, render_template, request, session

from services.rbac_decorators import login_required

logger = logging.getLogger("apex.tickets")

tickets_bp = Blueprint("tickets", __name__, url_prefix="/tickets")

# ── Static reference data ─────────────────────────────────────────────
PRODUCTS = [
    "Scalar i3", "Scalar i5", "Scalar i6", "Scalar i7", "Scalar i9",
    "Workstation WS1", "Workstation WS2", "Server SR1", "Server SR2",
    "NAS N1", "Thin Client TC1", "Display D24", "Display D27",
]

ENGINEERS = [
    "Rajesh Kumar", "Priya Sharma", "Amit Patel",
    "Sneha Gupta", "Vikram Singh", "Meera Nair",
]

CITIES = [
    "Mumbai", "Delhi", "Bangalore", "Chennai", "Hyderabad", "Pune",
    "Kolkata", "Ahmedabad", "Surat", "Jaipur", "Lucknow", "Chandigarh",
]

# ── Storage ───────────────────────────────────────────────────────────
_DATA_PATH = os.path.join(
    os.path.dirname(__file__), "..", "data", "tickets.json"
)


def _load() -> list[dict]:
    try:
        with open(_DATA_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save(tickets: list[dict]) -> None:
    os.makedirs(os.path.dirname(_DATA_PATH), exist_ok=True)
    with open(_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(tickets, f, indent=2, default=str)


def _gen_case_id() -> str:
    import uuid
    return "CASE" + datetime.now(tz=_IST).strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4].upper()


def _overdue(tickets: list[dict]) -> list[dict]:
    """Tickets with status OPEN for more than 3 days."""
    cutoff = datetime.now(tz=_IST).replace(tzinfo=None) - timedelta(days=3)
    result = []
    for t in tickets:
        if t["status"] != "OPEN":
            continue
        try:
            created = datetime.strptime(
                f"{t['call_date']} {t['call_time']}", "%Y-%m-%d %H:%M:%S"
            )
            if created < cutoff:
                result.append(t)
        except Exception:
            pass
    return result


# ── Routes ────────────────────────────────────────────────────────────

@tickets_bp.route("/")
@login_required
def index():
    from helpers import get_sales_stack, _display_name_from_email
    sales_stack = get_sales_stack()
    module_manifests = [
        item.to_dict()
        for item in sales_stack["manifest_service"].list_manifests(
            sales_stack["module_config"].enabled_modules
        )
    ]
    display_name = _display_name_from_email(session.get("user", ""))
    return render_template(
        "tickets/index.html",
        products=PRODUCTS,
        engineers=ENGINEERS,
        cities=CITIES,
        module_manifests=module_manifests,
        display_name=display_name,
    )



@tickets_bp.route("/api/create", methods=["POST"])
@login_required
def api_create():
    data = request.get_json(force=True)
    now = datetime.now(tz=_IST)
    ticket = {
        "case_id": _gen_case_id(),
        "product": data.get("product", ""),
        "serial_number": data.get("serial_number", ""),
        "oem_case_id": "",
        "company_name": data.get("company_name", ""),
        "city": data.get("city", ""),
        "problem_description": data.get("problem_description", ""),
        "contact_name": data.get("contact_name", ""),
        "contact_number": data.get("contact_number", ""),
        "contact_email": data.get("contact_email", ""),
        "alt_contact_name": data.get("alt_contact_name", ""),
        "alt_contact_number": data.get("alt_contact_number", ""),
        "alt_email": data.get("alt_email", ""),
        "call_date": now.strftime("%Y-%m-%d"),
        "call_time": now.strftime("%H:%M:%S"),
        "status": "OPEN",
        "assigned_to": "",
        "created_by": data.get("created_by", "call_center"),
        "notes": [],
    }
    tickets = _load()
    tickets.append(ticket)
    _save(tickets)
    logger.info("Ticket created: %s by %s", ticket["case_id"], ticket["created_by"])
    return jsonify({"ok": True, "case_id": ticket["case_id"], "ticket": ticket})


@tickets_bp.route("/api/list")
@login_required
def api_list():
    tickets = _load()
    status = request.args.get("status", "")
    engineer = request.args.get("engineer", "")
    if status:
        tickets = [t for t in tickets if t["status"] == status]
    if engineer:
        tickets = [t for t in tickets if t.get("assigned_to", "") == engineer]
    # newest first
    tickets = sorted(tickets, key=lambda t: t["case_id"], reverse=True)
    return jsonify(tickets)


@tickets_bp.route("/api/assign", methods=["POST"])
@login_required
def api_assign():
    data = request.get_json(force=True)
    case_id = data.get("case_id")
    engineer = data.get("engineer", "")
    tickets = _load()
    for t in tickets:
        if t["case_id"] == case_id:
            t["assigned_to"] = engineer
            t["status"] = "ASSIGNED"
            break
    _save(tickets)
    logger.info("Ticket %s assigned to %s", case_id, engineer)
    return jsonify({"ok": True})


@tickets_bp.route("/api/update-status", methods=["POST"])
@login_required
def api_update_status():
    data = request.get_json(force=True)
    case_id = data.get("case_id")
    new_status = data.get("status", "")
    if new_status not in ("OPEN", "ASSIGNED", "CLOSED"):
        return jsonify({"ok": False, "error": "Invalid status"}), 400
    tickets = _load()
    for t in tickets:
        if t["case_id"] == case_id:
            t["status"] = new_status
            break
    _save(tickets)
    return jsonify({"ok": True})


@tickets_bp.route("/api/note", methods=["POST"])
@login_required
def api_note():
    data = request.get_json(force=True)
    case_id = data.get("case_id")
    note = data.get("note", "").strip()
    if not note:
        return jsonify({"ok": False, "error": "Empty note"}), 400
    tickets = _load()
    for t in tickets:
        if t["case_id"] == case_id:
            t.setdefault("notes", []).append({
                "text": note,
                "ts": datetime.now(tz=_IST).strftime("%Y-%m-%d %H:%M"),
            })
            break
    _save(tickets)
    return jsonify({"ok": True})


@tickets_bp.route("/api/stats")
@login_required
def api_stats():
    tickets = _load()
    total = len(tickets)
    open_ = sum(1 for t in tickets if t["status"] == "OPEN")
    assigned = sum(1 for t in tickets if t["status"] == "ASSIGNED")
    closed = sum(1 for t in tickets if t["status"] == "CLOSED")
    alerts = len(_overdue(tickets))
    by_engineer: dict[str, int] = {}
    for t in tickets:
        eng = t.get("assigned_to", "")
        if eng:
            by_engineer[eng] = by_engineer.get(eng, 0) + 1
    return jsonify({
        "total": total,
        "open": open_,
        "assigned": assigned,
        "closed": closed,
        "alerts": alerts,
        "by_engineer": by_engineer,
    })
