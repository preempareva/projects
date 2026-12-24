"""Excel builder — one sheet per vendor company + a Summary sheet."""
import io
import logging

from services.pdf_extractor.config import FIELD_LABELS, OUTPUT_FIELDS

logger = logging.getLogger("apex.pdf_extractor")

COMPANY_COLORS = [
    "1B4F8A", "145A32", "6E2C00", "4A235A",
    "1A5276", "7B241C", "0B5345", "2E4057",
    "4D4D4D", "7D6608",
]

NUMERIC_FIELDS = {"qty", "unit_price", "amount"}
NUM_FORMATS = {"unit_price": "#,##0.00", "amount": "#,##0.00", "qty": "#,##0"}
COL_WIDTHS = {
    "invoice_no": 18, "invoice_date": 14, "po_no": 16,
    "line_no": 7, "model_item_no": 18, "description": 42,
    "qty": 8, "unit_price": 12, "amount": 14, "coo": 8,
}


def build_excel(all_data: dict) -> io.BytesIO:
    """
    all_data: {'Company Name': [row_dicts], ...}
    Builds an .xlsx with one sheet per company and a leading Summary sheet.
    """
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    thin = Side(style="thin", color="D0D0D0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # ── Per-company sheets ────────────────────────────────────────────────────
    for idx, (company, rows) in enumerate(all_data.items()):
        ws = wb.create_sheet(title=company[:31])
        color = COMPANY_COLORS[idx % len(COMPANY_COLORS)]

        hdr_fill = PatternFill("solid", start_color=color)
        hdr_font = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
        hdr_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

        for ci, (field, label) in enumerate(zip(OUTPUT_FIELDS, FIELD_LABELS), 1):
            c = ws.cell(row=1, column=ci, value=label)
            c.font = hdr_font
            c.fill = hdr_fill
            c.alignment = hdr_align
            c.border = border
        ws.row_dimensions[1].height = 28

        alt_fill = PatternFill("solid", start_color="F5F8FF")
        norm_fill = PatternFill("solid", start_color="FFFFFF")
        data_font = Font(name="Calibri", size=10)

        for ri, row in enumerate(rows, 2):
            fill = alt_fill if ri % 2 == 0 else norm_fill
            for ci, field in enumerate(OUTPUT_FIELDS, 1):
                val = row.get(field, "")
                if field in NUMERIC_FIELDS and val not in ("", None):
                    try:
                        val = float(str(val).replace(",", ""))
                    except (ValueError, TypeError):
                        pass
                c = ws.cell(row=ri, column=ci, value=val)
                c.font = data_font
                c.fill = fill
                c.border = border
                c.alignment = Alignment(
                    vertical="center",
                    wrap_text=(field == "description"),
                )
                if field in NUM_FORMATS:
                    c.number_format = NUM_FORMATS[field]

        for ci, field in enumerate(OUTPUT_FIELDS, 1):
            ws.column_dimensions[get_column_letter(ci)].width = COL_WIDTHS.get(field, 14)

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(OUTPUT_FIELDS))}1"

        last_row = len(rows) + 2
        ws.cell(row=last_row, column=1, value=f"Total: {len(rows)} line items").font = Font(
            name="Calibri", bold=True, size=10, italic=True, color="888888"
        )

    # ── Summary sheet (first tab) ─────────────────────────────────────────────
    ws_sum = wb.create_sheet(title="Summary", index=0)
    sum_fill = PatternFill("solid", start_color="2C3E50")
    for ci, title in enumerate(["Company", "Line Items", "Sheet"], 1):
        c = ws_sum.cell(row=1, column=ci, value=title)
        c.font = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
        c.fill = sum_fill
        c.alignment = Alignment(horizontal="center")
        c.border = border

    for ri, (company, rows) in enumerate(all_data.items(), 2):
        ws_sum.cell(row=ri, column=1, value=company).font = Font(name="Calibri", size=10)
        ws_sum.cell(row=ri, column=2, value=len(rows)).font = Font(name="Calibri", size=10)
        ws_sum.cell(row=ri, column=3, value=company[:31]).font = Font(
            name="Calibri", size=10, color="1B4F8A", underline="single"
        )
        for ci in range(1, 4):
            ws_sum.cell(row=ri, column=ci).border = border
            ws_sum.cell(row=ri, column=ci).alignment = Alignment(
                horizontal="center" if ci == 2 else "left"
            )

    ws_sum.column_dimensions["A"].width = 30
    ws_sum.column_dimensions["B"].width = 14
    ws_sum.column_dimensions["C"].width = 22
    ws_sum.row_dimensions[1].height = 24

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
