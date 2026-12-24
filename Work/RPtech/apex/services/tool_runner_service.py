import io
import json
import os
import time
import uuid
from contextlib import redirect_stderr, redirect_stdout


class ToolRunnerService:
    def __init__(self, repo, project_tracker_service, outputs_root: str = "data/workspace_outputs", python_runner_service=None):
        self.repo = repo
        self.project_tracker_service = project_tracker_service
        self.outputs_root = outputs_root
        self.python_runner_service = python_runner_service
        os.makedirs(self.outputs_root, exist_ok=True)
        self._handlers = {
            "workspace_snapshot": self._workspace_snapshot,
            "project_portfolio_rollup": self._project_portfolio_rollup,
            "document_exception_scan": self._document_exception_scan,
            "sales_health_snapshot": self._sales_health_snapshot,
        }

    def seed_curated_tools(self):
        tool_specs = (
            {
                "tool_name": "workspace_snapshot",
                "module_name": "tools",
                "category": "workspace.status",
                "description": "Capture a current workspace summary with dataset, attachment, and engagement details.",
                "entrypoint": "ToolRunnerService._workspace_snapshot",
                "input_schema": {},
                "output_schema": {"type": "object"},
                "dependency_json": {
                    "used_by": "Workspace owners and analysts",
                    "summary": "One-click snapshot of dataset, attachments, and usage.",
                    "primary_output": "Workspace JSON summary",
                    "download_label": "Download snapshot config",
                },
            },
            {
                "tool_name": "project_portfolio_rollup",
                "module_name": "tools",
                "category": "projects.rollup",
                "description": "Build a summary of the use-case tracker including ROI and progress rollups.",
                "entrypoint": "ToolRunnerService._project_portfolio_rollup",
                "input_schema": {},
                "output_schema": {"type": "object"},
                "dependency_json": {
                    "used_by": "PMO, AICOE, and business leads",
                    "summary": "Rolls portfolio progress, owners, and ROI into one response.",
                    "primary_output": "Project portfolio rollup",
                    "download_label": "Download rollup tool",
                },
            },
            {
                "tool_name": "document_exception_scan",
                "module_name": "tools",
                "category": "documents.exceptions",
                "description": "List document warnings, OCR-heavy files, and low-confidence attachments.",
                "entrypoint": "ToolRunnerService._document_exception_scan",
                "input_schema": {},
                "output_schema": {"type": "object"},
                "dependency_json": {
                    "used_by": "Document operations and support teams",
                    "summary": "Flags low-confidence and OCR-heavy attachments for review.",
                    "primary_output": "Exception review list",
                    "download_label": "Download scan tool",
                },
            },
            {
                "tool_name": "sales_health_snapshot",
                "module_name": "tools",
                "category": "sales.validation",
                "description": "Return the active sales dataset status and validation summary.",
                "entrypoint": "ToolRunnerService._sales_health_snapshot",
                "input_schema": {},
                "output_schema": {"type": "object"},
                "dependency_json": {
                    "used_by": "Sales analysts and business reviewers",
                    "summary": "Checks dataset readiness before deeper analysis or reporting.",
                    "primary_output": "Sales health summary",
                    "download_label": "Download health tool",
                },
            },
        )

        for spec in tool_specs:
            self.repo.upsert_workspace_tool(**spec)

    def list_catalog(self) -> list[dict]:
        self.seed_curated_tools()
        return self.repo.list_workspace_tools()

    def run_tool(self, tool_name: str, workspace_id: str, input_payload: dict | None = None) -> dict:
        self.seed_curated_tools()
        tool_meta = self.repo.get_workspace_tool(tool_name)
        if not tool_meta or not tool_meta.get("is_enabled"):
            raise ValueError(f"Tool '{tool_name}' is not registered in this workspace.")

        handler = self._handlers.get(tool_name)
        execution_type = tool_meta.get("execution_type") or "python_function"
        if handler is None and not execution_type.startswith("python_"):
            raise ValueError(f"Tool '{tool_name}' does not have an executable handler.")

        run_id = uuid.uuid4().hex[:12]
        self.repo.create_tool_run(
            run_id=run_id,
            workspace_id=workspace_id,
            tool_name=tool_name,
            module_name=tool_meta.get("module_name") or "tools",
            input_payload=input_payload or {},
        )

        started_at = time.perf_counter()
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        output_payload = {}
        artifact_path = ""
        status = "success"

        try:
            with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
                if handler is not None:
                    output_payload = handler(input_payload or {})
                    artifact_path = self._write_artifact(run_id, tool_name, output_payload)
                else:
                    external_run = self._run_external_tool(tool_meta, input_payload or {})
                    output_payload = external_run.get("output_payload") or {}
                    artifact_path = external_run.get("output_file_path") or ""
                    stdout_buffer.write(external_run.get("stdout_text") or "")
                    stderr_buffer.write(external_run.get("stderr_text") or "")
                    if not external_run.get("success"):
                        raise RuntimeError(external_run.get("stderr_text") or "Imported Python tool failed.")
        except Exception as error:
            status = "failed"
            stderr_buffer.write(str(error))
            output_payload = {"error": str(error)}

        elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
        self.repo.finalize_tool_run(
            run_id=run_id,
            run_status=status,
            output_payload=output_payload,
            stdout_text=stdout_buffer.getvalue(),
            stderr_text=stderr_buffer.getvalue(),
            output_file_path=artifact_path,
            elapsed_ms=elapsed_ms,
        )
        return self.repo.get_tool_run(run_id) or {
            "run_id": run_id,
            "run_status": status,
            "output_payload": output_payload,
            "stdout_text": stdout_buffer.getvalue(),
            "stderr_text": stderr_buffer.getvalue(),
            "output_file_path": artifact_path,
            "elapsed_ms": elapsed_ms,
        }

    def list_runs(self, limit: int = 20) -> list[dict]:
        return self.repo.list_tool_runs(limit=limit)

    def get_run(self, run_id: str) -> dict | None:
        return self.repo.get_tool_run(run_id)

    def _write_artifact(self, run_id: str, tool_name: str, output_payload: dict) -> str:
        artifact_dir = os.path.join(self.outputs_root, self.repo.tenant_id)
        os.makedirs(artifact_dir, exist_ok=True)
        artifact_path = os.path.join(artifact_dir, f"{tool_name}_{run_id}.json")
        with open(artifact_path, "w", encoding="utf-8") as handle:
            json.dump(output_payload, handle, indent=2, ensure_ascii=True)
        return artifact_path

    def _run_external_tool(self, tool_meta: dict, input_payload: dict) -> dict:
        if not self.python_runner_service:
            raise RuntimeError("Python runner service is not configured.")

        dependencies = tool_meta.get("dependencies") or {}
        timeout_seconds = dependencies.get("timeout_seconds", 60) if isinstance(dependencies, dict) else 60
        return self.python_runner_service.run_python_entrypoint(
            entrypoint=tool_meta.get("entrypoint") or "",
            input_payload=input_payload,
            timeout_seconds=timeout_seconds,
            project_key=self.repo.tenant_id,
        )

    def _workspace_snapshot(self, _input_payload: dict) -> dict:
        return {
            "dataset_status": self.repo.get_dataset_status(),
            "attachment_summary": self.repo.get_attachment_summary(),
            "workspace_engagement": self.repo.get_workspace_engagement(),
        }

    def _project_portfolio_rollup(self, _input_payload: dict) -> dict:
        return self.project_tracker_service.get_workspace_summary()

    def _document_exception_scan(self, _input_payload: dict) -> dict:
        attachments = self.repo.list_attachments(limit=50)
        flagged = [
            attachment
            for attachment in attachments
            if attachment.get("warnings") or attachment.get("ocr_used") or attachment.get("classification_confidence", 1) < 0.75
        ]
        return {
            "flagged_count": len(flagged),
            "flagged_attachments": flagged,
        }

    def _sales_health_snapshot(self, _input_payload: dict) -> dict:
        return {
            "dataset_status": self.repo.get_dataset_status(),
            "dataset_health": self.repo.get_dataset_health_report(),
            "summary": self.repo.get_sales_summary(),
        }
