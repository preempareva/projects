import json
import os
import subprocess
import sys
import uuid
from datetime import datetime


class PythonRunnerService:
    def __init__(self, outputs_root: str = "data/tool_outputs"):
        self.outputs_root = outputs_root
        os.makedirs(self.outputs_root, exist_ok=True)

    def run_python_entrypoint(
        self,
        *,
        entrypoint: str,
        input_payload: dict | None = None,
        timeout_seconds: int = 60,
        project_key: str = "default",
    ) -> dict:
        if not entrypoint or not os.path.exists(entrypoint):
            raise FileNotFoundError(f"Entrypoint not found: {entrypoint}")

        safe_project_key = project_key.replace(":", "-").replace("/", "-").replace("\\", "-")
        run_root = os.path.join(self.outputs_root, safe_project_key)
        os.makedirs(run_root, exist_ok=True)

        run_id = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        run_dir = os.path.join(run_root, f"apex_tool_{run_id}_{uuid.uuid4().hex[:8]}")
        os.makedirs(run_dir, exist_ok=False)
        input_path = os.path.join(run_dir, "input.json")
        output_path = os.path.join(run_dir, "output.json")

        with open(input_path, "w", encoding="utf-8") as handle:
            json.dump(input_payload or {}, handle, indent=2, ensure_ascii=True)

        command = [sys.executable, entrypoint, "--input", input_path, "--output", output_path]
        env = os.environ.copy()
        env["APEX_TOOL_INPUT"] = input_path
        env["APEX_TOOL_OUTPUT"] = output_path
        env["APEX_TOOL_RUN_DIR"] = run_dir

        result = subprocess.run(
            command,
            cwd=os.path.dirname(entrypoint) or None,
            capture_output=True,
            text=True,
            timeout=max(5, int(timeout_seconds or 60)),
            env=env,
        )

        output_payload = {}
        if os.path.exists(output_path):
            try:
                with open(output_path, "r", encoding="utf-8") as handle:
                    output_payload = json.load(handle)
            except Exception:
                output_payload = {}

        return {
            "return_code": result.returncode,
            "stdout_text": result.stdout or "",
            "stderr_text": result.stderr or "",
            "output_payload": output_payload,
            "output_file_path": output_path if os.path.exists(output_path) else "",
            "run_dir": run_dir,
            "success": result.returncode == 0,
        }
