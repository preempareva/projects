class PowerBIEmbedService:
    def build_embed_context(self, report: dict) -> dict:
        return {
            "report_name": report.get("report_name"),
            "workspace_name": report.get("workspace_name"),
            "dataset_id": report.get("dataset_id"),
            "report_id": report.get("report_id"),
            "embed_url": report.get("embed_url"),
        }
