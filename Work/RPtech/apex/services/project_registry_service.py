import os
import re
import tempfile
import threading
import uuid
from datetime import datetime

import duckdb


class ProjectRegistryService:
    def __init__(self, db_path: str):
        self.db_path = db_path
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._local = threading.local()
        self._resolve_path()
        self._ensure_schema()

    def _resolve_path(self):
        try:
            conn = duckdb.connect(self.db_path)
            conn.close()
        except Exception:
            fallback_dir = os.path.join(tempfile.gettempdir(), "apex_project_registry")
            os.makedirs(fallback_dir, exist_ok=True)
            self.db_path = os.path.join(
                fallback_dir, os.path.basename(self.db_path) or "project_registry.duckdb"
            )

    def _get_conn(self):
        conn = getattr(self._local, "connection", None)
        if conn is None:
            self._local.connection = duckdb.connect(self.db_path)
        return self._local.connection

    def _ensure_schema(self):
        conn = self._get_conn()
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_projects (
                owner_key VARCHAR,
                project_id VARCHAR,
                project_name VARCHAR,
                description VARCHAR,
                status VARCHAR,
                created_at TIMESTAMP,
                updated_at TIMESTAMP,
                last_opened_at TIMESTAMP,
                UNIQUE(owner_key, project_id)
            )
            """
        )
        # Migrate: add assignment/dept columns that were added after initial schema
        for col_name, col_type in [
            ("assigned_to", "VARCHAR"),
            ("assigned_by", "VARCHAR"),
            ("department", "VARCHAR"),
            ("priority", "VARCHAR"),
            ("trigger_frequency", "VARCHAR"),
        ]:
            try:
                conn.execute(f"ALTER TABLE workspace_projects ADD COLUMN {col_name} {col_type}")
            except Exception:
                pass  # Column already exists

    def _slugify(self, value: str) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
        return cleaned or f"project-{uuid.uuid4().hex[:8]}"

    def list_projects(self, owner_key: str) -> list[dict]:
        conn = self._get_conn()
        rows = conn.execute(
            """
            SELECT project_id, project_name, description, status, created_at, updated_at,
                   last_opened_at, assigned_to, assigned_by, department, priority, trigger_frequency
            FROM workspace_projects
            ORDER BY COALESCE(last_opened_at, updated_at, created_at) DESC, project_name ASC
            """
        ).fetchall()
        return [
            {
                "project_id": row[0],
                "project_name": row[1],
                "description": row[2] or "",
                "status": row[3] or "active",
                "created_at": row[4].isoformat() if row[4] else None,
                "updated_at": row[5].isoformat() if row[5] else None,
                "last_opened_at": row[6].isoformat() if row[6] else None,
                "assigned_to": row[7] or "",
                "assigned_by": row[8] or "",
                "department": row[9] or "",
                "priority": row[10] or "medium",
                "trigger_frequency": row[11] or "",
            }
            for row in rows
        ]


    def get_project(self, owner_key: str, project_id: str) -> dict | None:
        if not project_id:
            return None
        conn = self._get_conn()
        row = conn.execute(
            """
            SELECT project_id, project_name, description, status, created_at, updated_at,
                   last_opened_at, assigned_to, assigned_by, department, priority, trigger_frequency
            FROM workspace_projects
            WHERE project_id = ?
            LIMIT 1
            """,
            [project_id],
        ).fetchone()
        if not row:
            return None
        return {
            "project_id": row[0],
            "project_name": row[1],
            "description": row[2] or "",
            "status": row[3] or "active",
            "created_at": row[4].isoformat() if row[4] else None,
            "updated_at": row[5].isoformat() if row[5] else None,
            "last_opened_at": row[6].isoformat() if row[6] else None,
            "assigned_to": row[7] or "",
            "assigned_by": row[8] or "",
            "department": row[9] or "",
            "priority": row[10] or "medium",
            "trigger_frequency": row[11] or "",
        }

    def create_project(
        self,
        owner_key: str,
        project_name: str,
        description: str = "",
        preferred_id: str | None = None,
        assigned_to: str = "",
        assigned_by: str = "",
        department: str = "",
        priority: str = "medium",
        trigger_frequency: str = "",
    ) -> dict:
        base_id = self._slugify(preferred_id or project_name)
        project_id = base_id
        suffix = 1
        while self.get_project(owner_key, project_id):
            suffix += 1
            project_id = f"{base_id}-{suffix}"

        now = datetime.utcnow()
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO workspace_projects (
                owner_key, project_id, project_name, description, status,
                created_at, updated_at, last_opened_at,
                assigned_to, assigned_by, department, priority, trigger_frequency
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                owner_key, project_id, project_name.strip(), description.strip(), "active",
                now, now, now,
                assigned_to.strip(), assigned_by.strip(), department.strip(), priority.strip(), trigger_frequency.strip(),
            ],
        )
        return self.get_project(owner_key, project_id)

    def touch_project(self, owner_key: str, project_id: str) -> dict | None:
        now = datetime.utcnow()
        conn = self._get_conn()
        conn.execute(
            """
            UPDATE workspace_projects
            SET updated_at = ?, last_opened_at = ?
            WHERE project_id = ?
            """,
            [now, now, project_id],
        )
        return self.get_project(owner_key, project_id)

    def update_project(
        self,
        owner_key: str,
        project_id: str,
        *,
        project_name: str | None = None,
        description: str | None = None,
        status: str | None = None,
        assigned_to: str | None = None,
        assigned_by: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        trigger_frequency: str | None = None,
    ) -> dict | None:
        existing = self.get_project(owner_key, project_id)
        if not existing:
            return None

        now = datetime.utcnow()
        conn = self._get_conn()
        conn.execute(
            """
            UPDATE workspace_projects
            SET
                project_name = ?,
                description = ?,
                status = ?,
                assigned_to = ?,
                assigned_by = ?,
                department = ?,
                priority = ?,
                trigger_frequency = ?,
                updated_at = ?
            WHERE project_id = ?
            """,
            [
                (project_name or existing["project_name"]).strip(),
                (description if description is not None else existing.get("description", "")).strip(),
                (status or existing.get("status") or "active").strip(),
                (assigned_to if assigned_to is not None else existing.get("assigned_to", "")).strip(),
                (assigned_by if assigned_by is not None else existing.get("assigned_by", "")).strip(),
                (department if department is not None else existing.get("department", "")).strip(),
                (priority if priority is not None else existing.get("priority", "medium")).strip(),
                (trigger_frequency if trigger_frequency is not None else existing.get("trigger_frequency", "")).strip(),
                now,
                project_id,
            ],
        )
        return self.get_project(owner_key, project_id)

    def delete_project(self, owner_key: str, project_id: str) -> bool:
        conn = self._get_conn()
        existing = self.get_project(owner_key, project_id)
        if not existing:
            return False

        conn.execute(
            """
            DELETE FROM workspace_projects
            WHERE project_id = ?
            """,
            [project_id],
        )
        return True

    def ensure_default_project(self, owner_key: str, default_name: str, description: str = "") -> dict:
        conn = self._get_conn()
        now = datetime.utcnow()
        conn.execute(
            """
            INSERT INTO workspace_projects (
                owner_key, project_id, project_name, description, status,
                created_at, updated_at, last_opened_at,
                assigned_to, assigned_by, department, priority, trigger_frequency
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            [
                owner_key, "apex-workspace", default_name.strip(), description.strip(), "active",
                now, now, now,
                "", "", "", "medium", "",
            ],
        )
        row = conn.execute(
            "SELECT project_id FROM workspace_projects WHERE owner_key = ? LIMIT 1",
            [owner_key],
        ).fetchone()
        if row:
            return self.get_project(owner_key, row[0])
        return self.create_project(owner_key, default_name, description=description, preferred_id="apex-workspace")
