"""CSV/Excel ingestion for InventIQ — Stock Master, Orders, Open SO."""
import io
import logging

logger = logging.getLogger("apex.inventiq")

STOCK_MASTER_COLS = {"sku", "location", "stock_qty", "avg_daily_sales", "category"}
ORDERS_COLS = {"sku", "branch", "po_date", "so_date", "invoice_date", "delivery_date", "qty"}
OPEN_SO_COLS = {"sku", "location", "open_qty", "customer", "priority"}


def _normalize_header(h: str) -> str:
    return h.strip().lower().replace(" ", "_").replace("-", "_")


def parse_csv_bytes(data: bytes, expected_cols: set) -> tuple:
    """Returns (rows, warnings)."""
    import csv
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], ["Empty or unreadable file"]
    norm_fields = {_normalize_header(f): f for f in reader.fieldnames}
    missing = expected_cols - set(norm_fields.keys())
    warnings = [f"Missing columns: {', '.join(missing)}"] if missing else []
    rows = []
    for row in reader:
        norm_row = {_normalize_header(k): v for k, v in row.items()}
        if any(v.strip() for v in norm_row.values()):
            rows.append(norm_row)
    return rows, warnings


def parse_excel_bytes(data: bytes, expected_cols: set) -> tuple:
    """Returns (rows, warnings)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows_raw = list(ws.iter_rows(values_only=True))
    if not rows_raw:
        return [], ["Empty spreadsheet"]
    headers = [_normalize_header(str(h or "")) for h in rows_raw[0]]
    missing = expected_cols - set(headers)
    warnings = [f"Missing columns: {', '.join(missing)}"] if missing else []
    rows = []
    for raw_row in rows_raw[1:]:
        row = dict(zip(headers, [str(v or "") for v in raw_row]))
        if any(v.strip() for v in row.values()):
            rows.append(row)
    return rows, warnings


def ingest_file(filename: str, data: bytes, file_type: str) -> dict:
    """
    file_type: "stock_master" | "orders" | "open_so"
    Returns: { status, rows, warnings, file_type }
    """
    col_map = {
        "stock_master": STOCK_MASTER_COLS,
        "orders": ORDERS_COLS,
        "open_so": OPEN_SO_COLS,
    }
    expected = col_map.get(file_type, set())
    try:
        if filename.lower().endswith((".xlsx", ".xls")):
            rows, warnings = parse_excel_bytes(data, expected)
        else:
            rows, warnings = parse_csv_bytes(data, expected)
        return {
            "status": "success",
            "file_type": file_type,
            "rows": rows,
            "warnings": warnings,
            "count": len(rows),
        }
    except Exception as e:
        logger.error(f"Ingestion failed for {filename}: {e}")
        return {"status": "error", "error": str(e), "file_type": file_type}
