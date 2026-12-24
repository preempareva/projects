from datetime import datetime

import requests


class PowerBIQueryService:
    def __init__(self, repo, powerbi_service):
        self.repo = repo
        self.powerbi_service = powerbi_service

    def query_dataset(self, dataset_id: str, dax_query: str) -> dict:
        if not dataset_id or not dax_query:
            raise ValueError("dataset_id and dax_query are required.")
        if not self.powerbi_service.is_configured():
            raise RuntimeError("Power BI dataset querying is not configured.")

        token = self.powerbi_service._access_token()
        response = requests.post(
            f"https://api.powerbi.com/v1.0/myorg/datasets/{dataset_id}/executeQueries",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "queries": [{"query": dax_query}],
                "serializerSettings": {"includeNulls": True},
            },
            timeout=45,
        )
        response.raise_for_status()
        payload = response.json()
        results = payload.get("results", [])
        first_table = (
            results[0]
            .get("tables", [{}])[0]
            if results and isinstance(results[0], dict)
            else {}
        )
        rows = first_table.get("rows", [])
        query_run = {
            "run_id": datetime.utcnow().strftime("%Y%m%d%H%M%S%f"),
            "dataset_id": dataset_id,
            "dax_query": dax_query,
            "status": "success",
            "row_count": len(rows),
            "result_preview": rows[:25],
            "error_text": "",
        }
        self.repo.record_powerbi_query_run(query_run)
        return query_run
