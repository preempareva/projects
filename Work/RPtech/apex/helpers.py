import os
import re
import uuid

from flask import current_app, session

import extensions as ext
from models.module_config import ModuleConfig
from services.workspace_state_service import WorkspaceStateService


def _sanitize_sales_key(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return normalized or "anonymous"


def _get_project_owner_identity() -> tuple[str, str]:
    user_type = session.get("user_type")
    user_value = session.get("user") or ""

    if user_type == "authenticated" and user_value:
        return f"user-{_sanitize_sales_key(user_value)}", user_value

    if user_type == "guest":
        guest_token = session.get("sales_guest_token")
        if not guest_token:
            guest_token = uuid.uuid4().hex[:10]
            session["sales_guest_token"] = guest_token
        return f"guest-{guest_token}", f"Guest workspace {guest_token[:6]}"

    anon_token = session.get("sales_anon_token")
    if not anon_token:
        anon_token = uuid.uuid4().hex[:10]
        session["sales_anon_token"] = anon_token
    return f"anon-{anon_token}", f"Session {anon_token[:6]}"


def get_sales_workspace_identity() -> tuple[str, str]:
    owner_key, owner_label = _get_project_owner_identity()
    active_project_id = session.get("active_project_id")

    project = (
        ext.project_registry_service.get_project(owner_key, active_project_id)
        if active_project_id else None
    )
    if not project:
        # No active project — clear stale session keys and proceed without one
        session.pop("active_project_id", None)
        session.pop("active_project_name", None)
        session.pop("sales_tenant_id", None)
        session.pop("sales_workspace_label", None)
        session["project_owner_key"] = owner_key
        return owner_key, owner_label

    project = ext.project_registry_service.touch_project(owner_key, project["project_id"]) or project
    tenant_id = f"{owner_key}--{project['project_id']}"
    workspace_label = project["project_name"]

    session["project_owner_key"] = owner_key
    session["active_project_id"] = project["project_id"]
    session["active_project_name"] = workspace_label
    session["sales_tenant_id"] = tenant_id
    session["sales_workspace_label"] = workspace_label
    return tenant_id, workspace_label


def get_sales_module_config() -> ModuleConfig:
    user_type = session.get("user_type")
    user_value = session.get("user") or ""
    client_name = "Rashi Peripherals"
    # Use the role set by RBAC during login; fall back to viewer for non-authenticated users
    role = session.get("sales_role", "viewer") if user_type == "authenticated" else "viewer"

    if user_type == "authenticated":
        client_name = (
            "Rashi Peripherals"
            if user_value.endswith("@rptechindia.com")
            else "Customer Workspace"
        )

    return ModuleConfig(
        client_name=client_name,
        enabled_modules=("sales", "projects", "documents", "files", "excel", "tools", "powerbi", "sap_reports"),
        enabled_tools=(),
        assistant_mode=role,
        company_name=client_name,
    )


def get_sales_stack() -> dict:
    app_root = current_app.root_path
    tenant_id, workspace_label = get_sales_workspace_identity()
    module_config = get_sales_module_config()
    project_owner_key = session.get("project_owner_key") or _get_project_owner_identity()[0]
    active_project_id = session.get("active_project_id")
    active_project = ext.project_registry_service.get_project(project_owner_key, active_project_id)

    stack = ext.sales_context_factory.build(
        tenant_id=tenant_id,
        client_name=module_config.client_name,
        role=session.get("sales_role", "viewer"),
        enabled_modules=module_config.enabled_modules,
        enabled_tools=module_config.enabled_tools,
        tool_result_cache=ext.tool_result_cache,
    )
    stack["tenant_id"] = tenant_id
    stack["workspace_label"] = workspace_label
    stack["project_owner_key"] = project_owner_key
    stack["project"] = active_project or {}
    stack["projects"] = ext.project_registry_service.list_projects(project_owner_key)
    stack["project_registry_service"] = ext.project_registry_service
    stack["manifest_service"] = ext.workspace_manifest_service
    stack["workspace_state_service"] = WorkspaceStateService(
        stack["repo"],
        ext.workspace_manifest_service,
        stack["project_tracker_service"],
        stack["tool_runner_service"],
        static_root=os.path.join(app_root, "static"),
        sap_api_service=ext.sap_api_service,
        powerbi_service=stack.get("powerbi_service"),
        project_registry_service=ext.project_registry_service,
        owner_key=project_owner_key,
        ml_service=getattr(ext, "ml_service", None),
    )
    stack["sap_api_service"] = ext.sap_api_service
    stack["tool_result_cache"] = ext.tool_result_cache
    return stack


def _display_name_from_email(email: str | None) -> str:
    if not email or email == "_":
        return "Guest"
    local_part = email.split("@", 1)[0]
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", local_part).strip()
    return cleaned.title() if cleaned else email