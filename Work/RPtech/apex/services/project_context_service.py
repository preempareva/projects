class ProjectContextService:
    def __init__(self, company_name: str = "Rashi Peripherals"):
        self.company_name = company_name

    def get_project_status(self) -> dict:
        return {
            "program": f"Apex rollout for {self.company_name}",
            "current_focus": "Enterprise assistant polish, business modules, and workspace continuity",
            "demo_readiness": "Core demo flows are ready, with browser QA and final cleanup still pending.",
            "completed": [
                "SAP HANA follow-up continuity for show and summary requests",
                "Cleaner response tables, spacing, and output cards",
                "Login page refresh and removal of top KPI cards on the standard home screen",
                "Module-aware workspace foundation with execution trace support",
            ],
            "in_progress": [
                "Planner-lite orchestration for multi-step business questions",
                "Workspace attachments for spreadsheets, PDFs, DOCX, TXT, and PPT decks",
                "Sharper, more concise assistant summaries and follow-up prompts",
            ],
            "next_up": [
                "Desktop and mobile QA pass",
                "Deeper documents understanding and richer recommendation rules",
                "Inventory and finance module expansion",
            ],
        }
