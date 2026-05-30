import os

from agent.orchestrator_v2 import SalesAssistantOrchestrator
from agent.permissions import ToolPermissionContext
from agent.tool_registry import ToolRegistry
from models.module_config import ModuleConfig
from repositories.sales_repository import SalesRepository
from services.project_context_service import ProjectContextService
from services.project_tracker_service import ProjectTrackerService
from services.powerbi_embed_service import PowerBIEmbedService
from services.powerbi_query_service import PowerBIQueryService
from services.powerbi_service import PowerBIService
from services.python_runner_service import PythonRunnerService
from services.sales_ingestion_service import SalesIngestionService
from services.tool_import_service import ToolImportService
from services.tool_runner_service import ToolRunnerService
from services.visualization_service import VisualizationService
from tools.sales_tools import SalesTools
from tools.workspace_tools import WorkspaceTools


class SalesContextFactory:
    def __init__(self, db_root: str, llm_service, visualization_service: VisualizationService | None = None, ml_service=None):
        self.db_root = db_root
        self.ml_service = ml_service
        self.llm_service = llm_service
        self.visualization_service = visualization_service or VisualizationService()
        os.makedirs(self.db_root, exist_ok=True)

    def _workspace_db_path(self, tenant_id: str) -> str:
        safe_tenant = tenant_id.replace(":", "-").replace("/", "-").replace("\\", "-")
        return os.path.join(self.db_root, f"{safe_tenant}.duckdb")

    def build(
        self,
        tenant_id: str,
        client_name: str,
        role: str = "viewer",
        enabled_modules: tuple[str, ...] = ("sales", "projects", "documents", "files", "excel", "tools", "powerbi"),
        enabled_tools: tuple[str, ...] = (),
        tool_result_cache=None,
    ) -> dict:
        repo = SalesRepository(db_path=self._workspace_db_path(tenant_id), tenant_id=tenant_id)
        sales_tools = SalesTools(repo)
        project_context_service = ProjectContextService(company_name=client_name)
        project_tracker_service = ProjectTrackerService(repo)
        python_runner_service = PythonRunnerService()
        tool_runner_service = ToolRunnerService(repo, project_tracker_service, python_runner_service=python_runner_service)
        tool_import_service = ToolImportService(repo)
        powerbi_service = PowerBIService(repo)
        powerbi_query_service = PowerBIQueryService(repo, powerbi_service)
        powerbi_embed_service = PowerBIEmbedService()
        workspace_tools = WorkspaceTools(
            repo,
            project_context_service,
            project_tracker_service=project_tracker_service,
            tool_runner_service=tool_runner_service,
        )
        ml_tools = None
        if self.ml_service:
            from tools.ml_tools import MLTools
            ml_tools = MLTools(self.ml_service, lambda: tenant_id)
        tool_registry = ToolRegistry(sales_tools, workspace_tools, ml_tools=ml_tools)
        module_config = ModuleConfig(
            client_name=client_name,
            enabled_modules=enabled_modules,
            enabled_tools=enabled_tools,
            assistant_mode=role,
            company_name=client_name,
        )
        permission_context = ToolPermissionContext.from_module_config(
            module_config,
            client_id=tenant_id,
            role=role,
        )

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
            "assistant": SalesAssistantOrchestrator(
                tool_registry,
                self.llm_service,
                repo,
                visualization_service=self.visualization_service,
                tool_result_cache=tool_result_cache,
                tenant_id=tenant_id,
            ),
        }
