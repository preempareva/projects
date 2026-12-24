import json
import os
import re
import zipfile


class ToolImportService:
    SUPPORTED_EXTENSIONS = {".py", ".zip"}

    def __init__(self, repo, tools_root: str = "data/project_tools"):
        self.repo = repo
        self.tools_root = tools_root
        os.makedirs(self.tools_root, exist_ok=True)

    def _slugify(self, value: str) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
        return cleaned or "project-tool"

    def import_tool(
        self,
        *,
        file_storage,
        tool_name: str,
        module_name: str = "tools",
        category: str = "automation",
        description: str = "",
        entrypoint: str = "",
        dependencies: list[str] | None = None,
        input_schema: dict | None = None,
        output_schema: dict | None = None,
        version: str = "1.0.0",
        project_key: str = "default",
    ) -> dict:
        if not file_storage or not file_storage.filename:
            raise ValueError("A Python file or ZIP is required.")

        extension = os.path.splitext(file_storage.filename)[1].lower()
        if extension not in self.SUPPORTED_EXTENSIONS:
            raise ValueError("Only .py and .zip tool uploads are supported.")

        safe_tool_name = self._slugify(tool_name)
        safe_project_key = project_key.replace(":", "-").replace("/", "-").replace("\\", "-")
        tool_dir = os.path.join(self.tools_root, safe_project_key, safe_tool_name)
        os.makedirs(tool_dir, exist_ok=True)

        uploaded_path = os.path.join(tool_dir, os.path.basename(file_storage.filename))
        file_storage.save(uploaded_path)

        resolved_entrypoint = uploaded_path
        execution_type = "python_script_upload"

        if extension == ".zip":
            execution_type = "python_zip_upload"
            with zipfile.ZipFile(uploaded_path, "r") as archive:
                archive.extractall(tool_dir)

            manifest_path = os.path.join(tool_dir, "tool_manifest.json")
            if os.path.exists(manifest_path):
                with open(manifest_path, "r", encoding="utf-8") as handle:
                    manifest = json.load(handle)
                entrypoint = entrypoint or manifest.get("entrypoint", "")
                description = description or manifest.get("description", "")
                module_name = module_name or manifest.get("module", "tools")
                category = category or manifest.get("category", "automation")
                dependencies = dependencies or manifest.get("dependencies", [])
                input_schema = input_schema or manifest.get("input_schema", {})
                output_schema = output_schema or manifest.get("output_schema", {})

            if not entrypoint:
                candidate = next(
                    (
                        os.path.join(tool_dir, name)
                        for name in os.listdir(tool_dir)
                        if name.lower().endswith(".py")
                    ),
                    "",
                )
                entrypoint = os.path.relpath(candidate, tool_dir) if candidate else ""

            resolved_entrypoint = os.path.join(tool_dir, entrypoint)

        if not os.path.exists(resolved_entrypoint):
            raise FileNotFoundError(f"Tool entrypoint could not be resolved: {resolved_entrypoint}")

        self.repo.upsert_workspace_tool(
            tool_name=safe_tool_name,
            module_name=module_name or "tools",
            category=category or "automation",
            description=description or f"Imported tool: {tool_name}",
            entrypoint=resolved_entrypoint,
            execution_type=execution_type,
            input_schema=input_schema or {},
            output_schema=output_schema or {},
            dependency_json={
                "dependencies": dependencies or [],
                "uploaded_path": uploaded_path,
                "uploaded_file_name": os.path.basename(file_storage.filename),
                "summary": description or f"Imported tool: {tool_name}",
                "used_by": "Project users",
                "primary_output": "Uploaded Python tool",
            },
            version=version,
        )

        return self.repo.get_workspace_tool(safe_tool_name) or {
            "tool_name": safe_tool_name,
            "entrypoint": resolved_entrypoint,
            "execution_type": execution_type,
        }
