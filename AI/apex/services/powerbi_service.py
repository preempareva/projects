import os
from datetime import datetime

import requests


class PowerBIService:
    def __init__(self, repo):
        self.repo = repo
        self.tenant_id = os.getenv("POWERBI_TENANT_ID", "")
        self.client_id = os.getenv("POWERBI_CLIENT_ID", "")
        self.client_secret = os.getenv("POWERBI_CLIENT_SECRET", "")
        self.workspace_ids = [item.strip() for item in os.getenv("POWERBI_WORKSPACE_IDS", "").split(",") if item.strip()]
        self.scope = os.getenv("POWERBI_SCOPE", "https://analysis.windows.net/powerbi/api/.default")

    def is_configured(self) -> bool:
        return all([self.tenant_id, self.client_id, self.client_secret])

    def _access_token(self) -> str:
        if not self.is_configured():
            raise RuntimeError("Power BI credentials are not configured.")

        response = requests.post(
            f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
                "scope": self.scope,
            },
            timeout=30,
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def list_available_reports(self) -> dict:
        if not self.is_configured():
            return {
                "configured": False,
                "reports": [],
                "warning": "Power BI credentials are not configured in this environment.",
            }

        token = self._access_token()
        headers = {"Authorization": f"Bearer {token}"}
        reports = []

        if not self.workspace_ids:
            group_response = requests.get("https://api.powerbi.com/v1.0/myorg/groups", headers=headers, timeout=30)
            group_response.raise_for_status()
            self.workspace_ids = [group.get("id") for group in group_response.json().get("value", []) if group.get("id")]

        for workspace_id in self.workspace_ids:
            report_response = requests.get(
                f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/reports",
                headers=headers,
                timeout=30,
            )
            report_response.raise_for_status()
            for report in report_response.json().get("value", []):
                reports.append(
                    {
                        "report_name": report.get("name"),
                        "workspace_id": workspace_id,
                        "workspace_name": workspace_id,
                        "dataset_id": report.get("datasetId"),
                        "report_id": report.get("id"),
                        "embed_url": report.get("embedUrl"),
                    }
                )

        return {"configured": True, "reports": reports, "warning": ""}

    def connect_report(self, report_payload: dict) -> dict:
        record = {
            "report_name": report_payload.get("report_name") or "Power BI Report",
            "workspace_name": report_payload.get("workspace_name") or report_payload.get("workspace_id") or "Workspace",
            "workspace_id": report_payload.get("workspace_id") or "",
            "dataset_id": report_payload.get("dataset_id") or "",
            "report_id": report_payload.get("report_id") or "",
            "embed_url": report_payload.get("embed_url") or "",
            "connected_at": datetime.utcnow().isoformat(),
        }
        self.repo.upsert_powerbi_report(record)
        return record

    def list_connected_reports(self) -> list[dict]:
        return self.repo.list_powerbi_reports()
