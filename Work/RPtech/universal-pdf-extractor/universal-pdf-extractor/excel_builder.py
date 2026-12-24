import io
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from config import OUTPUT_COLS

def build_excel(all_data: dict) -> io.BytesIO:
    wb = Workbook()
    wb.remove(wb.active)

    thin   = Side(style='thin', color='D0D0D0')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    COMPANY_COLORS = [
        "1B4F8A", "145A32", "6E2C00", "4A235A",
        "1A5276", "7B241C", "0B5345", "2E4057",
        "4D4D4D", "7D6608",
    ]

    for idx, (company, rows) in enumerate(all_data.items()):
        ws = wb.create_sheet(title=company[:31])
        color = COMPANY_COLORS[idx % len(COMPANY_COLORS)]

        hdr_fill  = PatternFill('solid', start_color=color)
        hdr_font  = Font(name='Calibri', bold=True, color='FFFFFF', size=10)
        hdr_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

        for ci, col in enumerate(OUTPUT_COLS, 1):
            c = ws.cell(row=1, column=ci, value=col)
            c.font = hdr_font
            c.fill = hdr_fill
            c.alignment = hdr_align
            c.border = border
        ws.row_dimensions[1].height = 28

        alt_fill  = PatternFill('solid', start_color='F5F8FF')
        norm_fill = PatternFill('solid', start_color='FFFFFF')
        data_font = Font(name='Calibri', size=10)

        key_map = {
            "Invoice No":    "invoice_no",
            "Invoice Date":  "invoice_date",
            "PO#":           "po_no",
            "Line#":         "line_no",
            "Model / Item#": "model_item_no",
            "Description":   "description",
            "Qty":           "qty",
            "Unit Price":    "unit_price",
            "Amount":        "amount",
            "COO":           "coo",
        }

        for ri, row in enumerate(rows, 2):
            fill = alt_fill if ri % 2 == 0 else norm_fill
            for ci, col in enumerate(OUTPUT_COLS, 1):
                key = key_map[col]
                val = row.get(key, "")
                if col in ("Qty", "Unit Price", "Amount") and val != "":
                    try:
                        val = float(str(val).replace(',', ''))
                    except:
                        pass
                c = ws.cell(row=ri, column=ci, value=val)
                c.font      = data_font
                c.fill      = fill
                c.border    = border
                c.alignment = Alignment(vertical='center', wrap_text=(col == "Description"))
                if col in ("Unit Price", "Amount"):
                    c.number_format = '#,##0.00'
                if col == "Qty":
                    c.number_format = '#,##0'

        col_widths = {
            "Invoice No": 18, "Invoice Date": 14, "PO#": 16,
            "Line#": 7, "Model / Item#": 18, "Description": 42,
            "Qty": 8, "Unit Price": 12, "Amount": 14, "COO": 8
        }
        for ci, col in enumerate(OUTPUT_COLS, 1):
            ws.column_dimensions[get_column_letter(ci)].width = col_widths.get(col, 14)

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(OUTPUT_COLS))}1"

        last = len(rows) + 2
        ws.cell(row=last, column=1, value=f"Total: {len(rows)} line items").font = Font(
            name='Calibri', bold=True, size=10, italic=True, color='888888')

    # Summary sheet
    ws_sum = wb.create_sheet(title="Summary", index=0)
    sum_hdr_fill = PatternFill('solid', start_color='2C3E50')
    for ci, title in enumerate(["Company", "Line Items", "Sheet"], 1):
        c = ws_sum.cell(row=1, column=ci, value=title)
        c.font      = Font(name='Calibri', bold=True, color='FFFFFF', size=10)
        c.fill      = sum_hdr_fill
        c.alignment = Alignment(horizontal='center')
        c.border    = border

    for ri, (company, rows) in enumerate(all_data.items(), 2):
        ws_sum.cell(row=ri, column=1, value=company).font = Font(name='Calibri', size=10)
        ws_sum.cell(row=ri, column=2, value=len(rows)).font = Font(name='Calibri', size=10)
        ws_sum.cell(row=ri, column=3, value=company[:31]).font = Font(
            name='Calibri', size=10, color='1B4F8A', underline='single')
        for ci in range(1, 4):
            ws_sum.cell(row=ri, column=ci).border = border
            ws_sum.cell(row=ri, column=ci).alignment = Alignment(
                horizontal='center' if ci == 2 else 'left')

    ws_sum.column_dimensions['A'].width = 30
    ws_sum.column_dimensions['B'].width = 14
    ws_sum.column_dimensions['C'].width = 20
    ws_sum.row_dimensions[1].height = 24

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf