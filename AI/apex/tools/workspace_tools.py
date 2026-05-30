import time

from models.schemas import ToolResult


class WorkspaceTools:
    def __init__(self, repo, project_context_service, project_tracker_service=None, tool_runner_service=None):
        self.repo = repo
        self.project_context_service = project_context_service
        self.project_tracker_service = project_tracker_service
        self.tool_runner_service = tool_runner_service

    def get_dataset_health(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_dataset_health()
            return ToolResult(
                tool_name="getDatasetHealth",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getDatasetHealth", success=False, error=str(error))

    def get_project_status(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            status = self.project_context_service.get_project_status()
            rows = []
            rows.extend({"section": "Completed", "item": item} for item in status.get("completed", []))
            rows.extend({"section": "In Progress", "item": item} for item in status.get("in_progress", []))
            rows.extend({"section": "Next Up", "item": item} for item in status.get("next_up", []))
            rows.insert(0, {"section": "Current Focus", "item": status.get("current_focus", "Not set")})
            rows.insert(1, {"section": "Demo Readiness", "item": status.get("demo_readiness", "Not set")})
            return ToolResult(
                tool_name="getProjectStatus",
                success=True,
                data=rows,
                rows_returned=len(rows),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                metadata=status,
            )
        except Exception as error:
            return ToolResult(tool_name="getProjectStatus", success=False, error=str(error))

    def get_attachment_summary(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.list_attachments(limit=12)
            return ToolResult(
                tool_name="getAttachmentSummary",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                metadata=self.repo.get_attachment_summary(),
            )
        except Exception as error:
            return ToolResult(tool_name="getAttachmentSummary", success=False, error=str(error))

    def getWorkspaceStatus(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_workspace_status_rows()
            return ToolResult(
                tool_name="getWorkspaceStatus",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getWorkspaceStatus", success=False, error=str(error))

    def get_project_portfolio(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.list_usecases(limit=20)
            return ToolResult(
                tool_name="getProjectPortfolio",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                metadata=self.repo.get_usecase_dataset_status(),
            )
        except Exception as error:
            return ToolResult(tool_name="getProjectPortfolio", success=False, error=str(error))

    def get_project_roi_summary(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_usecase_roi_rollup()
            return ToolResult(
                tool_name="getProjectROISummary",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getProjectROISummary", success=False, error=str(error))

    def get_project_ocr_needed(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_usecases_needing_ocr()
            return ToolResult(
                tool_name="getProjectOCRNeeded",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getProjectOCRNeeded", success=False, error=str(error))

    def get_reusable_engines(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.project_tracker_service.get_reusable_engine_candidates() if self.project_tracker_service else []
            return ToolResult(
                tool_name="getReusableEngines",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getReusableEngines", success=False, error=str(error))

    def get_document_exceptions(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            attachments = self.repo.list_attachments(limit=30)
            data = [
                {
                    "file_name": item["file_name"],
                    "document_type": item["document_type"],
                    "ocr_used": item["ocr_used"],
                    "warnings": " | ".join(item.get("warnings", [])) or "None",
                }
                for item in attachments
                if item.get("warnings") or item.get("ocr_used")
            ]
            return ToolResult(
                tool_name="getDocumentExceptions",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getDocumentExceptions", success=False, error=str(error))

    def list_project_files(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.list_attachments(limit=40)
            return ToolResult(
                tool_name="listProjectFiles",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listProjectFiles", success=False, error=str(error))

    def list_project_outputs(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = [run for run in self.repo.list_tool_runs(limit=30) if run.get("output_file_path")]
            return ToolResult(
                tool_name="listProjectOutputs",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listProjectOutputs", success=False, error=str(error))

    def compare_recent_spreadsheets(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            spreadsheets = [item for item in self.repo.list_attachments(limit=20) if item.get("category") == "spreadsheet" and item.get("file_path")]
            if len(spreadsheets) < 2:
                data = []
            else:
                import pandas as pd

                first, second = spreadsheets[:2]
                first_df = pd.read_csv(first["file_path"]) if first["file_path"].lower().endswith(".csv") else pd.read_excel(first["file_path"])
                second_df = pd.read_csv(second["file_path"]) if second["file_path"].lower().endswith(".csv") else pd.read_excel(second["file_path"])
                first_columns = set(map(str, first_df.columns))
                second_columns = set(map(str, second_df.columns))
                data = [
                    {
                        "comparison": "Row Count",
                        first["file_name"]: len(first_df),
                        second["file_name"]: len(second_df),
                        "delta": len(first_df) - len(second_df),
                    },
                    {
                        "comparison": "Common Columns",
                        first["file_name"]: len(first_columns),
                        second["file_name"]: len(second_columns),
                        "delta": len(first_columns.intersection(second_columns)),
                    },
                ]
            return ToolResult(
                tool_name="compareRecentSpreadsheets",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="compareRecentSpreadsheets", success=False, error=str(error))

    def get_excel_validation(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_dataset_health()
            return ToolResult(
                tool_name="getExcelValidation",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getExcelValidation", success=False, error=str(error))

    def get_excel_exceptions(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            report = self.repo.get_dataset_health_report()
            data = [{"warning": warning} for warning in report.get("warnings", [])]
            return ToolResult(
                tool_name="getExcelExceptions",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="getExcelExceptions", success=False, error=str(error))

    def list_workspace_tools(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.tool_runner_service.list_catalog() if self.tool_runner_service else []
            return ToolResult(
                tool_name="listWorkspaceTools",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listWorkspaceTools", success=False, error=str(error))

    def list_tool_runs(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.tool_runner_service.list_runs(limit=15) if self.tool_runner_service else []
            return ToolResult(
                tool_name="listToolRuns",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listToolRuns", success=False, error=str(error))

    def list_powerbi_reports(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.list_powerbi_reports()
            return ToolResult(
                tool_name="listPowerBIReports",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listPowerBIReports", success=False, error=str(error))

    def list_powerbi_query_runs(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.list_powerbi_query_runs(limit=20)
            return ToolResult(
                tool_name="listPowerBIQueryRuns",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as error:
            return ToolResult(tool_name="listPowerBIQueryRuns", success=False, error=str(error))
