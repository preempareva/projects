"""
Seed script: wipe all projects and load use-case data.
Run from the apex/ directory:  python seed_projects.py
"""
import os, re, sys
from datetime import datetime
import duckdb

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "project_registry.duckdb")
OWNER_KEY = "user-jeetendra-dhakane-rptechindia-com"

USE_CASES = [
    ("AICOE26-001",  "BOS",           "Prarthana, Preem",                "Nipun Choudari",               "completed",   "Bulk Attachment Downloader",                                            "Bulk download all email attachments from a specific sender for a selected day or date range, auto-create a properly named folder, handle duplicates safely.",                                                                  "medium",    "Ad-hoc (high-volume days)"),
    ("AICOE26-002",  "Import-Export", "Prarthana, Preem",                "Sachin Naik",                  "completed",   "Daily Attachment Auto-Rename",                                          "Automatically download daily email attachments and rename them using rules (normal files renamed to first 7 digits; courier/HWAB files renamed with HWAB logic).",                                                            "medium",    "Daily"),
    ("AICOE26-003",  "BOS",           "Prarthana, Preem",                "Nipun Choudari",               "completed",   "Serial No. Extraction",                                                 "End-to-end automation to capture vendor emails, extract serial numbers from vendor-specific formats (HP PDFs, Lenovo ZIP/PDFs, ASUS Excel + mail table, Dell pending), produce standardized Excel outputs.",                  "high",      "Daily / per vendor invoice run"),
    ("AICOE26-004",  "Import-Export", "Preem",                           "Sachin Naik",                  "completed",   "ICEGATE Customs Duty Data Process",                                     "Manage and automate customs duty payment process including deferred duty tracking and payments.",                                                                                                                              "high",      "Fortnightly"),
    ("AICOE26-005",  "Import-Export", "Preem",                           "Sachin Naik",                  "completed",   "Power BI Insights Dashboard",                                           "Convert manual weekly/monthly reporting into a Power BI dashboard with defined KPIs, clean data model, drill-down filters, exception views, and a presentation-ready insight deck.",                                          "high",      "Weekly/Monthly"),
    ("AICOE26-006",  "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "BIS CRS R-Number Lookup",                                               "Automate BIS portal searching for a list of models to fetch missing CRS R-numbers, update the same Excel file row-wise with status (found/not found).",                                                                       "medium",    "As needed"),
    ("AICOE26-007",  "Import-Export", "Preem",                           "Sachin Naik",                  "on-hold",     "IDPMS Excel Validator",                                                 "Automate IDPMS Excel preparation by applying manager-defined formatting, mappings, and validation rules, generating a clean output sheet plus an exceptions tab with audit trail/versioning.",                                  "medium",    "Periodic (cycle-based)"),
    ("AICOE26-008",  "Claims",        "Naina",                           "Sanskruti Bhosle",             "completed",   "Claims PDF Activity Extractor",                                         "Auto-save claim email attachments, extract Activity Number and Description from attached PDFs, rename/store files accordingly, and write extracted fields into an Excel tracker.",                                             "medium",    "On new mail"),
    ("AICOE26-009",  "Claims",        "Vrushabh",                        "Kapil Ruia, Digambar Bhandekar","completed",  "Email Body Table Extractor",                                            "Extract tabular data from the latest email thread/body and export it into a structured Excel file with timestamps and basic validation.",                                                                                      "medium",    "Daily"),
    ("AICOE26-010",  "BOS",           "Shreya, Mridul",                  "Nipun Choudari",               "completed",   "Email Data Consolidator (Structured)",                                  "Extract both structured fields from incoming emails, standardize them into one consolidated Excel dataset, and support daily processing with traceable run logs.",                                                             "high",      "Daily"),
    ("AICOE26-011",  "BOS",           "Shreya, Mridul",                  "Nipun Choudari",               "completed",   "Reference Data Auto-Entry",                                             "Automatically populate a main Excel file by mapping and entering values from a reference dataset, with validation checks, overwrite rules, and an exception list.",                                                            "low",       "Daily"),
    ("AICOE26-012",  "Claims",        "Vrushabh",                        "Kiran Patkar",                 "completed",   "Rebate Calculation Email Data",                                         "Automated GST invoice email data extraction using Power Automate and Excel Power Query. Emails saved to folder, Power Query extracts key fields and calculates GST (18%) and Total.",                                         "high",      "On new mail"),
    ("AICOE26-013",  "BOS",           "Shreya, Mridul",                  "Nipun Choudari",               "completed",   "Email Data Consolidator (Unstructured)",                                "Extract unstructured fields from incoming emails, standardize them into one consolidated Excel dataset, and support daily processing with traceable run logs.",                                                                "high",      "Daily"),
    ("AICOE26-014",  "SAP",           "Preem, Mridul, Shreya",           "Priya Waingankar",             "in-progress", "Rent Agreement Data Extraction & Audit Automation",                    "Automate extraction of key data fields from multilingual rent agreement documents and validate them against SAP records with highlighted references and summarized output.",                                                    "high",      "Quarterly"),
    ("AICOE26-015",  "BOS",           "Prarthana, Preem",                "Nipun Choudari",               "completed",   "Serial No. to Rashi Partcode Mapping",                                 "Maps the Serial Number to the corresponding Rashi Partcode Number in the Master file.",                                                                                                                                       "high",      "Daily"),
    ("AICOE26-016",  "Marketing",     "Preem, Prarthana, Naina, Shreya", "Vaishali Shinde",              "completed",   "Product Master Creation",                                               "Consolidate multiple product sheets from different teams into one clean, standardized Product Master dataset with distinct entries, proper formatting, and consistent field structures.",                                       "high",      "As needed / Periodic"),
    ("AICOE26-017",  "BOS",           "Preem",                           "Nipun Choudari",               "completed",   "Branch Shared Folder Auto Download",                                    "Automatically downloads files from the shared folders of all branches into the designated location using Power Automate.",                                                                                                     "medium",    "Daily"),
    ("AICOE26-018",  "Claims",        "Shreya",                          "Sunil Sharma",                 "completed",   "Automated Extraction of Data from Email and its Attachments",           "Automatically process incoming emails, extract order details from embedded tables and PDF quote attachments, and populate structured data into a master Excel table.",                                                         "high",      "On new mail"),
    ("AICOE26-019",  "Claims",        "Naina",                           "Kiran Patkar",                 "completed",   "SPC Claims Data PDF Extraction",                                        "Compare Monthly SPC Claims Data and PDF and extract both data into a file.",                                                                                                                                                  "medium",    "On vendor PDF receipt"),
    ("AICOE26-020",  "Audit",         "Preem",                           "",                             "completed",   "Audit Log Message Identifier Extractor & Merger",                       "Extract rows from production audit log files where the Message Identifier is one of BUY, BUZ, CUK, CUL, CUM, CUN, CUO, CUP, merge the filtered outputs folder-wise.",                                                       "high",      "As needed"),
    ("AICOE26-021",  "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "Invoice Table Extraction from PDF/Email Attachments",                   "Automatically extract invoice table data from incoming PDF invoices or email attachments and convert it into a structured Excel/output format.",                                                                               "low",       "Weekly"),
    ("AICOE26-022",  "BOS",           "Preem",                           "Nipun Choudari",               "completed",   "Infiniti PO PDF Extraction, Mapping & Final Excel Automation",          "Extract line-item data from Infiniti purchase order PDFs, apply mapping from reference Excel sheets, and generate a final structured Excel output along with exception tracking.",                                            "high",      "As needed"),
    ("AICOE26-023",  "CRM",           "Prarthana",                       "",                             "completed",   "SAP API Data Fetch and SQL Database Update",                            "Develop a script to fetch data from SAP through API endpoints and push the retrieved data into a SQL database in a structured format.",                                                                                       "medium",    "Daily"),
    ("AICOE26-024",  "Import-Export", "Preem",                           "Sachin Naik",                  "completed",   "Power BI Reporting & Insight Deck Automation",                          "Redesign the existing weekly/monthly reporting process by building an interactive Power BI dashboard with standardized KPI definitions and automated PPT insight deck generation.",                                           "high",      "Weekly/Monthly"),
    ("AICOE26-025",  "BOS",           "Prarthana",                       "Nipun Choudari",               "completed",   "Automated Plant-Wise Email Dispatch with Excel Data",                   "A Python script reads an input Excel file containing plant-wise data rows and an email configuration Excel file, matches data by plant number, and automatically sends formatted emails.",                                    "medium",    "Daily"),
    ("AICOE26-026",  "BOS",           "Shreya, Mridul",                  "Vilas Chavan",                 "completed",   "Email-Based Excel Data Mapping & Master Sheet Automation",              "Automates extraction of data from Excel attachments received via email and maps required fields into a centralized master Excel sheet using Power Automate.",                                                                  "high",      "On new mail"),
    ("AICOE26-027",  "Marketing",     "Preem, Prarthana, Naina, Shreya", "Vaishali Shinde",              "in-progress", "Marketing Master Data",                                                 "Part 2 of Product Master: Integrate and map additional data sources (Sales, Ageing, Transit, Stock, Vendor Order Sheet) into the consolidated Product Master with 6 months of historical data.",                             "high",      "Weekly/Monthly"),
    ("AICOE26-028",  "Claims",        "Vrushabh",                        "Kiran Patkar",                 "completed",   "Automated Integration of Portal Data with CC & REL Contract Mapping",   "Automated mapping of portal records with contract data using a concatenated key (Invoice + MTM + Qty) for CC and REL segments.",                                                                                              "high",      "Daily"),
    ("AICOE26-029",  "BOS",           "Shreya, Mridul",                  "Akshay Ambekar",               "in-progress", "Automated Invoice Data Extraction",                                     "Automatically download invoice PDFs and Excel attachments from vendor emails, extract and clean relevant data, and populate a structured master Excel file.",                                                                  "high",      "On new mail"),
    ("AICOE26-030",  "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "BIS CRS R-Number Lookup – Version 2",                                   "Automate verification of BIS CRS R-Numbers using Country and Brand Name and enrich the dataset by adding Expired BIS Status and Validity Date from BIS records.",                                                            "high",      "Weekly"),
    ("AICOE26-031",  "Import-Export", "Preem",                           "Sachin Naik",                  "completed",   "HAWB-Based Document Auto-Organization",                                 "Automatically process and organize Final OOC and First Copy PDFs by extracting Invoice and HAWB numbers, then locating or creating corresponding HAWB folders and saving files accordingly.",                                 "high",      "Daily"),
    ("AICOE26-032",  "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "Invoice Table Extraction – Logitech, Honeywell, Panduit",               "Automatically extract invoice table data from incoming PDFs (Logitech, Honeywell, Panduit) and convert it into a structured Excel output.",                                                                                  "medium",    "Weekly"),
    ("AICOE026-033", "Finance",       "Prarthana",                       "Ram Gopal Yadav",              "completed",   "PL vs SAP Reconciliation & Validation",                                 "Cross-reference PL (Profit & Loss) records against SAP source data, identify discrepancies, and consolidate all mismatched rows into a master sheet with errors highlighted.",                                               "medium",    "Daily"),
    ("AICOE026-034", "BOS",           "Shreya, Mridul",                  "Siddhesh Kudav",               "completed",   "Teachmint Invoice PDF Data Extraction",                                 "Automatically download Teachmint invoice PDFs and Excel attachments from vendor emails, extract and clean relevant data, and populate a structured master Excel file.",                                                       "high",      "On new mail"),
    ("AICOE026-035", "BOS",           "Shreya, Mridul",                  "Samrudhi Agre",                "completed",   "Automated Email Table Extraction & Excel Report Generation",             "Automatically extracts product tables from Outlook emails, transforms and maps data, and generates a structured Excel report without manual intervention.",                                                                   "high",      "On new mail"),
    ("AICOE026-036", "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "Universal Invoice Extractor",                                           "One universal solution for every company to fetch specific and defined columns from invoice PDFs using LLM-powered extraction.",                                                                                               "medium",    "Weekly"),
    ("AICOE026-037", "Claims",        "Vrushabh",                        "Kiran Patkar",                 "in-progress", "Lenovo Branch Claim Automation",                                        "Automating the CC REL portal files and Sachin mail files into Branch claim format; whenever data is appended or changed it should render on the branch claim format file.",                                                   "high",      "Monthly"),
    ("AICOE026-038", "Marcom",        "Naina, Vrushabh",                 "Seema Panicker",               "completed",   "Voucher File Automation",                                               "Auto create folders and files from RD name and BP name respectively, insert respective data into Excel files and password protect them.",                                                                                     "high",      "Quarterly"),
    ("AICOE026-039", "BOS",           "Shreya, Mridul",                  "Diya Mudaliar",                "completed",   "Automated Email Table Extraction",                                      "Automatically extracts product tables from Outlook emails, transforms and maps data, and generates a structured Excel report without manual intervention.",                                                                "high",      "On new mail"),
    ("AICOE026-040", "BOS",           "Shreya, Mridul",                  "Siddhesh Kudav",               "in-progress", "Automated Email Excel Table Extraction",                                 "Automatically extracts product tables from Outlook emails, transforms and maps data, and generates a structured Excel report without manual intervention.",                                                                "high",      "On new mail"),
    ("AICOE26-041",  "CRM",           "Preem",                           "Neelan, Preeyesh",             "completed",   "CRM Data Preparation & Validation Process",                             "Manage and automate CRM data file processing, formatting, and validation for application readiness.",                                                                                                                      "high",      "Fortnightly"),
    ("AICOE26-042",  "Import-Export", "Prarthana, Vrushabh",             "Sachin Naik",                  "completed",   "PDF to Excel Extractor for AMD, NVIDIA, Intel",                         "Automatically extract invoice table data from incoming PDF invoices or invoice attachments and convert it into a structured Excel output.",                                                                                "high",      "Daily"),
    ("AICOE26-043",  "Import-Export", "Prarthana",                       "Sachin Naik",                  "completed",   "Master File Creation of Duty Calculation",                              "Two input Excel files (PDF-extracted and BIS number) are mapped through material number into the master Excel file.",                                                                                                    "medium",    "Weekly"),
    ("AICOE26-044",  "Marcom",        "Vrushabh, Naina, Mridul",         "Seema Panicker",               "completed",   "Automated RD/BP Voucher Distribution & Secure Multi-Voucher Handling", "A Python-based automation that extracts gift card data from a master file, cleanses it, and distributes individual records to specific Business Partner Excel files with secure handling for multi-voucher BPs.",            "high",      "Quarterly"),
    ("AICOE26-045",  "Import-Export", "Preem",                           "Sachin Naik",                  "completed",   "MIS Report Automated Email Dispatcher",                                 "Daily automated logistics MIS report processing — reads SAP API data, applies 4 business rules, generates brand-wise coordinator Excel files with multi-sheet structure, and emails them to respective recipients.",         "high",      "Daily"),
]


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "project"


def main():
    if not os.path.exists(DB_PATH):
        print(f"DB not found at {DB_PATH} — will be created.")
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    conn = duckdb.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS workspace_projects (
            owner_key VARCHAR,
            project_id VARCHAR,
            project_name VARCHAR,
            description VARCHAR,
            status VARCHAR,
            created_at TIMESTAMP,
            updated_at TIMESTAMP,
            last_opened_at TIMESTAMP,
            UNIQUE(owner_key, project_id)
        )
    """)
    for col, typ in [
        ("assigned_to", "VARCHAR"), ("assigned_by", "VARCHAR"),
        ("department", "VARCHAR"), ("priority", "VARCHAR"),
        ("trigger_frequency", "VARCHAR"),
    ]:
        try:
            conn.execute(f"ALTER TABLE workspace_projects ADD COLUMN {col} {typ}")
        except Exception:
            pass

    # Delete only seeded use-case projects for this owner (not the default Apex Workspace)
    deleted = conn.execute(
        "DELETE FROM workspace_projects WHERE owner_key = ? AND project_id != 'apex-workspace'",
        [OWNER_KEY]
    ).rowcount
    print(f"Deleted {deleted} existing project(s) for owner '{OWNER_KEY}'.")

    now = datetime.utcnow()
    for (uc_id, dept, it_owner, biz_owner, status, name, desc, priority, freq) in USE_CASES:
        pid = slugify(uc_id)
        conn.execute(
            """
            INSERT INTO workspace_projects (
                owner_key, project_id, project_name, description, status,
                created_at, updated_at, last_opened_at,
                assigned_to, assigned_by, department, priority, trigger_frequency
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [OWNER_KEY, pid, name, desc, status, now, now, now,
             it_owner, biz_owner, dept, priority, freq],
        )
        print(f"  + [{dept}] {name}")

    conn.close()
    print(f"\nDone — {len(USE_CASES)} projects seeded for owner '{OWNER_KEY}'.")


if __name__ == "__main__":
    main()
