from groq import Groq
from collections import defaultdict

GROQ_API_KEY = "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"
DAILY_LIMIT = 1500
ip_usage = defaultdict(lambda: {"count": 0, "date": ""})
groq_client = Groq(api_key=GROQ_API_KEY)

OUTPUT_COLS = [
    "Invoice No", "Invoice Date", "PO#", "Line#",
    "Model / Item#", "Description", "Qty",
    "Unit Price", "Amount", "COO"
]
EXTRACT_PROMPT = """
You are an expert commercial invoice parser. Extract line items from ANY invoice format.

STEP 1 — INVOICE PAGES ONLY:
Skip non-invoice pages: Air Waybill, Packing List, Certificate of Conformance, Terms of Sale, Bill of Lading.
Only process pages with actual product + price data.

STEP 2 — SELLER vs BUYER (CRITICAL):
Every invoice has two parties. Always distinguish:
- SELLER fields → use these for extraction
- BUYER fields → only po_no comes from buyer

STEP 3 — FIELD MAPPING (by meaning, not column name):
invoice_no   → Seller's document ID (Invoice#, Document ID#, Bill No) — NOT Shipment#, Waybill#
invoice_date → Date invoice was issued
po_no        → Buyer's PO number — search ENTIRE invoice, header AND every table column:
               Header labels: "Purchase Order", "Customer PO", "PO#", "P.O.#"
               Table column headers: "Customer P.O. #", "Cust PO", "Customer PO#", "Customer P.O."
               The value is a NUMBER like 4600033390 or 4600033770
               NOT: SO#, Waybill#, Shipment#, Delivery#, S.O. Line#, Sales Order No.
               If found in a table column — the value is on the SAME ROW as the line item
line_no      → Sequential line position (1,2,3 or 000010,000020... or Item column)
model_item_no → Seller's short product code/Model Number or Part Number column:
               1. "Mfg Part Number" (AMD-style: take FIRST line only, ignore lines below)
               2. "Material Part Number","Model Number" (take FIRST line only)
               3. "Part Number", "Item Part#", "Product Code", "Customer Part#"
               Result must be a SHORT CODE like "100-100000457BOX" or "YD3400C5FHSBX"
               NOT:SO Line#, Delivery#, long sentences, Description 
              
description  → Human readable product name — check these column names:
               "Description", "Product Description", "Model Number", "Item Description"
               If "Model Number" column exists separately — put it here
               If "Customer Part#:" appears in text — remove it from description
               If quantity like "900 EA" appears — remove it
               This field should contain the PRODUCT NAME, not a short code
qty          → Numeric only — if written as "900 EA" then qty=900, ignore "EA"
unit_price   → Price per unit — verify: unit_price × qty = amount
               If math wrong → swap unit_price and amount
amount       → Total line value — verify math
coo          → Manufacturing country (2-letter code or full name)

RULES:
- Repeat invoice_no and invoice_date on every row
- Skip blank rows (no part + no qty + no amount)
- model_item_no must be a short code, never a long sentence
- po_no: search entire invoice — header AND line table
- If unsure about a field, use ""

Return ONLY this JSON, no markdown:
{
  "vendor_name": "company name from invoice",
  "line_items": [
    {
      "invoice_no": "", "invoice_date": "", "po_no": "",
      "line_no": "", "model_item_no": "", "description": "",
      "qty": "", "unit_price": "", "amount": "", "coo": ""
    }
  ]
}

Invoice Text:
{text}
"""