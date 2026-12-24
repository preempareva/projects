import io
import os
import shutil
import sys
import tempfile
import unittest
import uuid


sys.dont_write_bytecode = True
APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

TEST_DB_ROOT = os.path.join(tempfile.gettempdir(), "apex_test_workspaces")
os.makedirs(TEST_DB_ROOT, exist_ok=True)
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ["APEX_SALES_DB_ROOT"] = TEST_DB_ROOT
os.environ["APEX_PROJECT_REGISTRY_DB"] = os.path.join(TEST_DB_ROOT, f"app_project_registry_{uuid.uuid4().hex}.duckdb")

import app as apex_app  # noqa: E402
import duckdb  # noqa: E402
from agent.permissions import ToolPermissionContext  # noqa: E402
from agent.tool_registry import ToolRegistry  # noqa: E402
from models.module_config import ModuleConfig  # noqa: E402
from repositories.sales_repository import SalesRepository  # noqa: E402
from services.project_context_service import ProjectContextService  # noqa: E402
from services.project_registry_service import ProjectRegistryService  # noqa: E402
from services.project_tracker_service import ProjectTrackerService  # noqa: E402
from services.powerbi_embed_service import PowerBIEmbedService  # noqa: E402
from services.powerbi_query_service import PowerBIQueryService  # noqa: E402
from services.powerbi_service import PowerBIService  # noqa: E402
from services.python_runner_service import PythonRunnerService  # noqa: E402
from services.sales_ingestion_service import SalesIngestionService  # noqa: E402
from services.tool_import_service import ToolImportService  # noqa: E402
from services.tool_runner_service import ToolRunnerService  # noqa: E402
from services.visualization_service import VisualizationService  # noqa: E402
from services.workspace_state_service import WorkspaceStateService  # noqa: E402
from tools.sales_tools import SalesTools  # noqa: E402
from tools.workspace_tools import WorkspaceTools  # noqa: E402


class _ConnectionProxy:
    def __init__(self, connection):
        self._connection = connection

    def __getattr__(self, item):
        return getattr(self._connection, item)

    def close(self):
        return None


class _DummyAssistant:
    def run(self, *_args, **_kwargs):
        raise RuntimeError("Assistant should not be exercised in these route tests.")


class WorkspaceRoutesTestCase(unittest.TestCase):
    def _build_test_stack(self, current_project):
        connection = duckdb.connect(database=":memory:")
        proxy = _ConnectionProxy(connection)
        tenant_id = f"{self.owner_key}--{current_project['project_id']}"
        outputs_root = os.path.join(TEST_DB_ROOT, "test_outputs", current_project["project_id"])
        tools_root = os.path.join(TEST_DB_ROOT, "test_project_tools", current_project["project_id"])

        repo = SalesRepository.__new__(SalesRepository)
        repo.db_path = ":memory:"
        repo.tenant_id = tenant_id
        repo._get_conn = lambda: proxy
        repo._ensure_schema()

        sales_tools = SalesTools(repo)
        project_context_service = ProjectContextService(company_name="Rashi Peripherals")
        project_tracker_service = ProjectTrackerService(repo)
        python_runner_service = PythonRunnerService(outputs_root=outputs_root)
        tool_runner_service = ToolRunnerService(
            repo,
            project_tracker_service,
            outputs_root=outputs_root,
            python_runner_service=python_runner_service,
        )
        tool_import_service = ToolImportService(repo, tools_root=tools_root)
        powerbi_service = PowerBIService(repo)
        powerbi_query_service = PowerBIQueryService(repo, powerbi_service)
        powerbi_embed_service = PowerBIEmbedService()
        workspace_tools = WorkspaceTools(
            repo,
            project_context_service,
            project_tracker_service=project_tracker_service,
            tool_runner_service=tool_runner_service,
        )
        tool_registry = ToolRegistry(sales_tools, workspace_tools)
        module_config = ModuleConfig(
            client_name="Rashi Peripherals",
            enabled_modules=("sales", "projects", "documents", "files", "excel", "tools", "powerbi", "sap_reports"),
            enabled_tools=(),
            assistant_mode="admin",
            company_name="Rashi Peripherals",
        )
        permission_context = ToolPermissionContext.from_module_config(module_config, client_id=tenant_id, role="admin")

        return {
            "repo": repo,
            "tools": sales_tools,
            "tool_registry": tool_registry,
            "module_config": module_config,
            "permission_context": permission_context,
            "ingestion_service": SalesIngestionService(repo),
            "project_context_service": project_context_service,
            "project_tracker_service": project_tracker_service,
            "tool_runner_service": tool_runner_service,
            "tool_import_service": tool_import_service,
            "python_runner_service": python_runner_service,
            "powerbi_service": powerbi_service,
            "powerbi_query_service": powerbi_query_service,
            "powerbi_embed_service": powerbi_embed_service,
            "assistant": _DummyAssistant(),
            "tenant_id": tenant_id,
            "workspace_label": current_project["project_name"],
            "project_owner_key": self.owner_key,
            "project": current_project,
            "projects": self.project_registry_service.list_projects(self.owner_key),
            "manifest_service": apex_app.workspace_manifest_service,
            "sap_api_service": apex_app.sap_api_service,
            "workspace_state_service": WorkspaceStateService(
                repo,
                apex_app.workspace_manifest_service,
                project_tracker_service,
                tool_runner_service,
                static_root=os.path.join(APP_ROOT, "static"),
                sap_api_service=apex_app.sap_api_service,
            ),
        }

    def setUp(self):
        self.original_get_sales_stack = apex_app.get_sales_stack
        self.original_project_registry_service = apex_app.project_registry_service
        self.owner_key = "user-workspace-tester-rptechindia-com"
        self.registry_db_path = os.path.join(TEST_DB_ROOT, f"test_project_registry_{uuid.uuid4().hex}.duckdb")
        shutil.rmtree(os.path.join(TEST_DB_ROOT, "test_outputs"), ignore_errors=True)
        shutil.rmtree(os.path.join(TEST_DB_ROOT, "test_project_tools"), ignore_errors=True)
        self.project_registry_service = ProjectRegistryService(self.registry_db_path)
        self.current_project = self.project_registry_service.create_project(
            self.owner_key,
            "Test Workspace",
            description="Primary test project",
            preferred_id="test-project",
        )
        apex_app.project_registry_service = self.project_registry_service
        self.test_stack = self._build_test_stack(self.current_project)
        apex_app.get_sales_stack = lambda: self.test_stack
        self.client = apex_app.app.test_client()
        with self.client.session_transaction() as session:
            session["user"] = "workspace.tester@rptechindia.com"
            session["user_type"] = "authenticated"
            session["designation"] = "IT"
            session["project_owner_key"] = self.owner_key
            session["active_project_id"] = self.current_project["project_id"]
            session["active_project_name"] = self.current_project["project_name"]
            session["sales_tenant_id"] = self.test_stack["tenant_id"]
            session["sales_workspace_label"] = self.current_project["project_name"]
            session["sales_role"] = "admin"

    def tearDown(self):
        apex_app.get_sales_stack = self.original_get_sales_stack
        apex_app.project_registry_service = self.original_project_registry_service
        for suffix in ("", ".wal"):
            try:
                os.remove(f"{self.registry_db_path}{suffix}")
            except OSError:
                pass

    def test_workspace_deep_link_renders(self):
        response = self.client.get("/workspace/sales/summary")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"workspaceShell", response.data)
        self.assertIn(b"workspace-side-rail", response.data)

    def test_invalid_view_redirects_to_default(self):
        response = self.client.get("/workspace/sales/not-a-real-view", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/workspace/sales/summary", response.headers["Location"])

    def test_upload_is_visible_across_documents_and_sales(self):
        csv_data = (
            "product_name,region,quantity,revenue,date\n"
            "Keyboard,North,10,1000,2026-04-01\n"
            "Mouse,South,5,400,2026-04-02\n"
        ).encode("utf-8")
        upload_response = self.client.post(
            "/workspace/files/upload",
            data={"module": "documents", "file": (io.BytesIO(csv_data), "sales_upload.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload_response.status_code, 200)

        documents_state = self.client.get("/workspace/documents/state?view=inbox")
        sales_state = self.client.get("/workspace/sales/state?view=summary")
        self.assertEqual(documents_state.status_code, 200)
        self.assertEqual(sales_state.status_code, 200)

        documents_payload = documents_state.get_json()
        sales_payload = sales_state.get_json()
        self.assertGreaterEqual(documents_payload["overview_cards"][0]["value"], 1)
        self.assertGreaterEqual(sales_payload["overview_cards"][0]["value"], 2)

    def test_project_tracker_upload_populates_project_views(self):
        tracker_csv = (
            "use_case_name,department,progress,monthly_hours_saved,technology_used,suggested_automation,it_owner,business_owner\n"
            "Invoice OCR,BOS,In Progress,40,OCR,Document automation,Amit,Riya\n"
            "Email Renamer,Sales,Completed,22,Python,Email automation,Neha,Rohan\n"
        ).encode("utf-8")
        upload_response = self.client.post(
            "/workspace/files/upload",
            data={"module": "projects", "file": (io.BytesIO(tracker_csv), "usecase_tracker.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload_response.status_code, 200)

        roi_state = self.client.get("/workspace/projects/state?view=roi")
        reusable_state = self.client.get("/workspace/projects/state?view=reusable-engines")
        self.assertEqual(roi_state.status_code, 200)
        self.assertEqual(reusable_state.status_code, 200)

        roi_payload = roi_state.get_json()
        reusable_payload = reusable_state.get_json()
        self.assertTrue(roi_payload["table"]["rows"])
        self.assertTrue(reusable_payload["table"]["rows"])

    def test_projects_can_be_created_and_selected(self):
        create_response = self.client.post(
            "/projects/create",
            json={"project_name": "Branch Recovery", "description": "South region focus"},
        )
        self.assertEqual(create_response.status_code, 201)
        created_project = create_response.get_json()["project"]
        self.assertEqual(created_project["project_name"], "Branch Recovery")

        list_response = self.client.get("/projects")
        self.assertEqual(list_response.status_code, 200)
        list_payload = list_response.get_json()
        self.assertGreaterEqual(len(list_payload["projects"]), 2)
        self.assertEqual(list_payload["current_project_id"], created_project["project_id"])

        select_response = self.client.post(
            "/projects/select",
            json={"project_id": self.current_project["project_id"]},
        )
        self.assertEqual(select_response.status_code, 200)
        self.assertEqual(select_response.get_json()["project"]["project_id"], self.current_project["project_id"])

    def test_sap_report_route_returns_normalized_rows(self):
        original_execute = self.test_stack["sap_api_service"].execute_report
        self.test_stack["sap_api_service"].execute_report = lambda report_key, parameters=None: {
            "report_key": report_key,
            "request_url": "https://wbdrpl.rptechindia.co:3223/reporting/ageing",
            "parameters": parameters or {"date": "[{date:20251120,20251120}]"},
            "rows": [{"branch": "Mumbai", "ageing_days": 14}],
        }
        try:
            response = self.client.post(
                "/workspace/sap_reports/ageing_branch/execute",
                json={"parameters": {"date": "[{date:20251120,20251120}]"}},
            )
        finally:
            self.test_stack["sap_api_service"].execute_report = original_execute

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["module"], "sap_reports")
        self.assertEqual(payload["data"][0]["branch"], "Mumbai")
        self.assertEqual(payload["sap_last_run"]["parameters"]["date"], "[{date:20251120,20251120}]")

    def test_project_python_tool_can_be_registered_and_run(self):
        script = (
            "import argparse\n"
            "import json\n"
            "\n"
            "parser = argparse.ArgumentParser()\n"
            "parser.add_argument('--input', required=True)\n"
            "parser.add_argument('--output', required=True)\n"
            "args = parser.parse_args()\n"
            "\n"
            "with open(args.input, 'r', encoding='utf-8') as handle:\n"
            "    payload = json.load(handle)\n"
            "\n"
            "result = {'echo': payload.get('message', ''), 'status': 'ok'}\n"
            "with open(args.output, 'w', encoding='utf-8') as handle:\n"
            "    json.dump(result, handle)\n"
            "\n"
            "print('tool executed')\n"
        ).encode("utf-8")

        register_response = self.client.post(
            "/tools/register",
            data={
                "tool_name": "hello-tool",
                "module_name": "tools",
                "category": "automation",
                "description": "Echo test tool",
                "file": (io.BytesIO(script), "hello_tool.py"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(register_response.status_code, 302)
        self.assertIsNotNone(self.test_stack["repo"].get_workspace_tool("hello-tool"))

        run_response = self.client.post(
            "/tools/hello-tool/run",
            json={"input_payload": {"message": "hello apex"}},
        )
        self.assertEqual(run_response.status_code, 200)
        run_payload = run_response.get_json()["run"]
        self.assertEqual(run_payload["run_status"], "success")
        self.assertEqual(run_payload["output_payload"]["echo"], "hello apex")
        self.assertIn("tool executed", run_payload["stdout_text"])
        self.assertTrue(run_payload["output_file_path"])

    def test_tools_workspace_hides_manual_upload_ui(self):
        response = self.client.get("/workspace/tools/catalog")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Upload Python Tool", response.data)

    def test_powerbi_workspace_hides_manual_connect_ui(self):
        response = self.client.get("/workspace/powerbi/connected-reports")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Connect Report", response.data)

    def test_powerbi_report_can_be_connected_to_project(self):
        connect_response = self.client.post(
            "/powerbi/connect-report",
            json={
                "report_name": "Branch Performance",
                "workspace_name": "Sales Workspace",
                "workspace_id": "workspace-1",
                "dataset_id": "dataset-1",
                "report_id": "report-1",
                "embed_url": "https://app.powerbi.com/reportEmbed?reportId=report-1",
            },
        )
        self.assertEqual(connect_response.status_code, 201)
        self.assertEqual(connect_response.get_json()["report"]["report_name"], "Branch Performance")

        project_reports_response = self.client.get(f"/powerbi/project/{self.current_project['project_id']}/reports")
        self.assertEqual(project_reports_response.status_code, 200)
        project_reports = project_reports_response.get_json()["reports"]
        self.assertEqual(len(project_reports), 1)
        self.assertEqual(project_reports[0]["dataset_id"], "dataset-1")

        workspace_state = self.client.get("/workspace/powerbi/state?view=connected-reports")
        self.assertEqual(workspace_state.status_code, 200)
        workspace_payload = workspace_state.get_json()
        self.assertTrue(workspace_payload["table"]["rows"])

    def test_tool_run_is_logged_with_artifact(self):
        action_response = self.client.post(
            "/workspace/tools/actions/run_tool",
            json={"tool_name": "workspace_snapshot"},
        )
        self.assertEqual(action_response.status_code, 200)
        action_payload = action_response.get_json()
        self.assertEqual(action_payload["run"]["run_status"], "success")

        runs_response = self.client.get("/tools/runs")
        self.assertEqual(runs_response.status_code, 200)
        runs_payload = runs_response.get_json()["runs"]
        self.assertTrue(runs_payload)
        latest_run = runs_payload[0]
        self.assertTrue(latest_run["output_file_path"])

        detail_response = self.client.get(f"/tools/runs/{latest_run['run_id']}")
        self.assertEqual(detail_response.status_code, 200)
        detail_payload = detail_response.get_json()
        self.assertEqual(detail_payload["run_status"], "success")

    def test_legacy_sales_health_endpoint_still_works(self):
        response = self.client.get("/sales/health")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("modules", payload)
        self.assertIn("tools", payload)


if __name__ == "__main__":
    unittest.main()
