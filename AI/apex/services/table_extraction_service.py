class TableExtractionService:
    def __init__(self):
        try:
            import pdfplumber  # type: ignore
            self.pdfplumber = pdfplumber
        except Exception:
            self.pdfplumber = None

    def is_available(self) -> bool:
        return self.pdfplumber is not None

    def extract_tables_from_pdf(self, file_path: str, max_pages: int = 5) -> list[dict]:
        if not self.is_available():
            return []

        tables = []
        try:
            with self.pdfplumber.open(file_path) as pdf:
                for page_index, page in enumerate(pdf.pages[:max_pages], start=1):
                    extracted_tables = page.extract_tables() or []
                    for table_index, table in enumerate(extracted_tables, start=1):
                        if not table:
                            continue
                        sanitized = [
                            [str(cell).strip() if cell is not None else "" for cell in row]
                            for row in table
                            if row and any(cell is not None and str(cell).strip() for cell in row)
                        ]
                        if sanitized:
                            tables.append(
                                {
                                    "page": page_index,
                                    "table_index": table_index,
                                    "rows": sanitized,
                                }
                            )
        except Exception:
            return []

        return tables

    def summarize_tables(self, tables: list[dict], max_tables: int = 2, max_rows: int = 3) -> str:
        preview_chunks = []
        for table in tables[:max_tables]:
            rows = table.get("rows", [])[:max_rows]
            rendered_rows = [" | ".join(row) for row in rows if row]
            if rendered_rows:
                preview_chunks.append(f"Page {table.get('page')}: " + " ; ".join(rendered_rows))
        return "\n".join(preview_chunks).strip()
