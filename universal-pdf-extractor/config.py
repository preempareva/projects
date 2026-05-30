from groq import Groq
from collections import defaultdict
from dotenv import load_dotenv
import os

load_dotenv()
api_key = os.getenv("GROQ_API_KEY") 
DAILY_LIMIT = 1500
ip_usage = defaultdict(lambda: {"count": 0, "date": ""})
groq_client = Groq(api_key=api_key)

OUTPUT_COLS = [
    "Invoice No", "Invoice Date", "PO#", "Line#",
    "Model / Item#", "Description", "Qty",
    "Unit Price", "Amount", "COO"
]
EXTRACT_PROMPT = """
Extract all line items from this commercial invoice. Return JSON only.

For each line item find:
- invoice_no: main invoice/document number
- invoice_date: invoice date
- po_no: Customer PO number — labeled as "Customer PO#" or "Customer PO Number", value starts with 460. Per line if different per row
- line_no: line/item/pos/seq number
- model_item_no: part number/material number/SKU — short code only, never a description sentence. Join if split across lines
- description: product name only, no codes or part numbers
- qty: quantity number only
- unit_price: price per unit
- amount: total line value (Extension/Extended Value/Ext.Price/Net Amount). Never use unit_price as amount
- coo: always present near COO column, extract 2-letter code or country name only

Rules:
- Extract every line item, skip technical metadata rows (RPM, HTS, ECCN, cache, weight rows)
- Repeat invoice_no, invoice_date on every row
- If field missing use ""

Return ONLY:
{
  "vendor_name": "",
  "line_items": [
    {
      "invoice_no": "", "invoice_date": "", "po_no": "",
      "line_no": "", "model_item_no": "", "description": "",
      "qty": "", "unit_price": "", "amount": "", "coo": ""
    }
  ]
}

Invoice text:
{text}
"""