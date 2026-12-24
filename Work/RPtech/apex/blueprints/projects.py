"""Projects blueprint — CRUD operations for user project workspaces."""
import logging

from flask import Blueprint, jsonify, redirect, request, session, url_for

import extensions as ext
from helpers import _get_project_owner_identity

logger = logging.getLogger("apex")

projects_bp = Blueprint("projects", __name__)


def _require_user():
    """Return (owner_key, None) or (None, error_response) for auth guard."""
    if "user" not in session:
        return None, (jsonify({"error": "Unauthenticated"}), 401)
    owner_key = session.get("project_owner_key") or _get_project_owner_identity()[0]
    return owner_key, None


@projects_bp.route("/projects")
def list_projects():
    owner_key, err = _require_user()
    if err:
        return err
    current_project_id = session.get("active_project_id")
    return jsonify({
        "projects": ext.project_registry_service.list_projects(owner_key),
        "current_project_id": current_project_id,
    })


@projects_bp.route("/projects/create", methods=["POST"])
def create_project():
    owner_key, err = _require_user()
    if err:
        return err

    payload = request.get_json(silent=True) or request.form
    project_name = (payload.get("project_name") or "").strip()
    description = (payload.get("description") or "").strip()
    if not project_name:
        return jsonify({"error": "project_name is required"}), 400

    project = ext.project_registry_service.create_project(
        owner_key, project_name,
        description=description,
        assigned_to=(payload.get("assigned_to") or "").strip(),
        assigned_by=(payload.get("assigned_by") or "").strip(),
        department=(payload.get("department") or "").strip(),
        priority=(payload.get("priority") or "medium").strip(),
        trigger_frequency=(payload.get("trigger_frequency") or "").strip(),
    )
    session["active_project_id"] = project["project_id"]
    session["active_project_name"] = project["project_name"]
    session.pop("sales_tenant_id", None)
    session.pop("sales_workspace_label", None)

    if request.is_json:
        return jsonify({"project": project}), 201
    return redirect(url_for("home.index"))


@projects_bp.route("/projects/select", methods=["POST"])
def select_project():
    owner_key, err = _require_user()
    if err:
        return err

    payload = request.get_json(silent=True) or request.form
    project_id = (payload.get("project_id") or "").strip()
    if not project_id:
        return jsonify({"error": "project_id is required"}), 400

    project = ext.project_registry_service.touch_project(owner_key, project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    session["active_project_id"] = project["project_id"]
    session["active_project_name"] = project["project_name"]
    session.pop("sales_tenant_id", None)
    session.pop("sales_workspace_label", None)

    if request.is_json:
        return jsonify({"project": project})

    redirect_path = payload.get("next") or url_for("home.index")
    return redirect(redirect_path)


@projects_bp.route("/projects/update", methods=["POST"])
def update_project():
    owner_key, err = _require_user()
    if err:
        return err

    payload = request.get_json(silent=True) or request.form
    project_id = (payload.get("project_id") or "").strip()
    if not project_id:
        return jsonify({"error": "project_id is required"}), 400

    # Use-case cards have project_id prefixed with "uc-"
    if project_id.startswith("uc-"):
        from helpers import get_sales_stack
        use_case_id = project_id[3:]
        repo = get_sales_stack().get("repo")
        if not repo:
            return jsonify({"error": "Repository unavailable"}), 503
        updated = repo.update_usecase_fields(
            use_case_id,
            use_case_name=(payload.get("project_name") or "").strip() or None,
            description=(payload.get("description") or "").strip() if payload.get("description") is not None else None,
            progress=(payload.get("status") or "").strip() or None,
            it_owner=(payload.get("assigned_to") or "").strip() if payload.get("assigned_to") is not None else None,
            business_owner=(payload.get("assigned_by") or "").strip() if payload.get("assigned_by") is not None else None,
            department=(payload.get("department") or "").strip() if payload.get("department") is not None else None,
        )
        if not updated:
            return jsonify({"error": "Use case not found"}), 404
        return jsonify({"project": updated})

    project = ext.project_registry_service.update_project(
        owner_key,
        project_id,
        project_name=(payload.get("project_name") or "").strip() or None,
        description=(payload.get("description") or "").strip() if payload.get("description") is not None else None,
        status=(payload.get("status") or "").strip() or None,
        assigned_to=(payload.get("assigned_to") or "").strip() if payload.get("assigned_to") is not None else None,
        assigned_by=(payload.get("assigned_by") or "").strip() if payload.get("assigned_by") is not None else None,
        department=(payload.get("department") or "").strip() if payload.get("department") is not None else None,
        priority=(payload.get("priority") or "").strip() if payload.get("priority") is not None else None,
        trigger_frequency=(payload.get("trigger_frequency") or "").strip() if payload.get("trigger_frequency") is not None else None,
    )
    if not project:
        return jsonify({"error": "Project not found"}), 404

    if session.get("active_project_id") == project["project_id"]:
        session["active_project_name"] = project["project_name"]
        session["sales_workspace_label"] = project["project_name"]

    if request.is_json:
        return jsonify({"project": project})

    return redirect(request.referrer or url_for("workspace.workspace_page", module="projects", view="portfolio"))


@projects_bp.route("/projects/delete", methods=["POST"])
def delete_project():
    owner_key, err = _require_user()
    if err:
        return err

    payload = request.get_json(silent=True) or request.form
    project_id = (payload.get("project_id") or "").strip()
    if not project_id:
        return jsonify({"error": "project_id is required"}), 400

    deleted = ext.project_registry_service.delete_project(owner_key, project_id)
    if not deleted:
        return jsonify({"error": "Project not found"}), 404

    if session.get("active_project_id") == project_id:
        session.pop("active_project_id", None)
        session.pop("active_project_name", None)
        session.pop("sales_tenant_id", None)
        session.pop("sales_workspace_label", None)

    if request.is_json:
        return jsonify({
            "deleted": True,
            "projects": ext.project_registry_service.list_projects(owner_key),
        })

    return redirect(request.referrer or url_for("workspace.workspace_page", module="projects", view="portfolio"))


@projects_bp.route("/projects/deselect", methods=["POST"])
def deselect_project():
    if "user" not in session:
        return jsonify({"error": "Unauthenticated"}), 401
    session.pop("active_project_id", None)
    session.pop("active_project_name", None)
    session.pop("sales_tenant_id", None)
    session.pop("sales_workspace_label", None)
    return jsonify({"deselected": True})
