import json, re
from config import groq_client, EXTRACT_PROMPT

MODELS = [
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "gemma-3-27b-it",
]

SKIP_KEYWORDS = [
    'Freight Payment', 'Ship Method', 'Gross Weight',
    'Net Weight', 'No. of Pack', 'Customer pick-up',
    'CERTIFIED TRUE', 'RECEIVED BY'
    # 'Delivery No:' hata diya — context tootne se rows miss ho rahi thi
]

HEADER_END_MARKERS = [
    'ITEM NO.', 'ITEM NO', 'Material No.',
    'Sr.No', 'S.No', 'Sr No', 'SrNo',
    'Line No', 'LINE NO', 'Line#', 'LINE#',
    'Description', 'DESCRIPTION',
    'Unit Price', 'UNIT PRICE', 'Rate', 'RATE',
    'Part No', 'PART NO', 'Part Number',
]

def smart_trim(text: str, max_chars: int = 6000) -> str:
    lines = text.split('\n')
    useful_lines = []
    skip_count = 0
    header_done = False

    for line in lines:
        if not header_done:
            if any(marker in line for marker in HEADER_END_MARKERS):
                header_done = True
                useful_lines.append(line)
            else:
                skip_count += 1
            continue

        if any(kw in line for kw in SKIP_KEYWORDS):
            skip_count += 1
            continue
        useful_lines.append(line)

    # ← YEH SAFETY NET ADD KARO:
    # Agar koi marker match nahi hua toh original text use karo
    if not header_done:
        print("WARNING: No header marker found — using full text")
        result = '\n'.join(
            l for l in lines
            if not any(kw in l for kw in SKIP_KEYWORDS)
        )
    else:
        result = '\n'.join(useful_lines)

    print(f"Smart trim: {len(text)} → {len(result)} chars (skipped {skip_count} lines)")
    return result[:max_chars]
def fix_incomplete_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        print("JSON incomplete — trimming to last complete item...")
        last_brace = raw.rfind('},')
        if last_brace != -1:
            raw = raw[:last_brace+1] + '\n  ]\n}'
            return json.loads(raw)
        raise

def validate_and_fix_rows(items: list) -> list:
    fixed = []
    for row in items:
        # Blank row skip karo
        if not row.get('description') and not row.get('model_item_no') and not row.get('qty'):
            continue

        # Customer Part# description se remove karo
        desc = row.get('description', '') or ''
        for marker in ['Customer Part#:', 'Customer Part:', 'Cust Part#:']:
            if marker in desc:
                desc = desc[:desc.index(marker)].strip()
        row['description'] = desc

        # Model bahut chota hai toh description ka part model mein merge karo
        model = row.get('model_item_no', '') or ''
        if model and len(model) < 15 and desc:
            if not any(kw in desc for kw in ['Customer Part', 'Cust Part', 'Part#']):
                row['model_item_no'] = (model + ' ' + desc).strip()
                row['description'] = ''
                print(f"Merged short model with description: {row['model_item_no']}")

        # unit_price × qty = amount verify karo
        try:
            qty = float(str(row.get('qty', '') or '').replace(',', '').split()[0])
            up  = float(str(row.get('unit_price', '') or '').replace(',', '').split()[0])
            amt = float(str(row.get('amount', '') or '').replace(',', '').split()[0])

            if qty > 0 and up > 0 and amt > 0:
                calc = round(qty * up, 2)
                if abs(calc - amt) > 1:
                    calc2 = round(qty * amt, 2)
                    if abs(calc2 - up) < 1:
                        row['unit_price'], row['amount'] = row['amount'], row['unit_price']
                        print(f"Fixed swap — line {row.get('line_no')}")
        except:
            pass

        fixed.append(row)
    return fixed

def call_ai(text: str) -> dict:
    chunk_size = 6000
    raw_chunks = [text[i:i+chunk_size] for i in range(0, min(len(text), 25000), chunk_size)]

    all_items = []
    vendor_name = "Unknown"
    invoice_no = ""
    invoice_date = ""
    po_no = ""

    for idx, chunk in enumerate(raw_chunks):
        useful = smart_trim(chunk, max_chars=6000)

        if idx > 0 and invoice_no:
            header = f"Invoice No: {invoice_no}, Invoice Date: {invoice_date}, PO No: {po_no}\n"
            useful = header + useful

        prompt = EXTRACT_PROMPT.replace("{text}", useful)
        print(f"Chunk {idx+1}/{len(raw_chunks)} — chars: {len(useful)}")

        last_error = None
        for model in MODELS:
            try:
                print(f"Trying model: {model}")
                response = groq_client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=6000
                )
                raw = response.choices[0].message.content.strip()
                if not raw:
                    print(f"Model {model} returned empty response, trying next...")
                    continue
                raw = re.sub(r'^```[\w]*\s*', '', raw)
                raw = re.sub(r'\s*```$', '', raw)
                raw = raw.strip()
                data = fix_incomplete_json(raw)

                if idx == 0:
                    vendor_name = data.get('vendor_name', 'Unknown') or 'Unknown'
                    items = data.get('line_items', [])
                    if items:
                        invoice_no = items[0].get('invoice_no', '')
                        invoice_date = items[0].get('invoice_date', '')
                        po_no = items[0].get('po_no', '')

                items = validate_and_fix_rows(data.get('line_items', []))
                all_items.extend(items)
                print(f"Chunk {idx+1} rows: {len(items)}, Total: {len(all_items)}")
                break

            except Exception as e:
                err = str(e)
                print(f"Model {model} failed: {err[:100]}")
                if '429' in err or '413' in err or 'Expecting value' in err:
                    last_error = e
                    continue
                raise e

        if last_error and len(all_items) == 0:
            raise last_error

    # Duplicate rows remove karo
    seen = set()
    unique_items = []
    for item in all_items:
        key = (item.get('line_no', ''), item.get('model_item_no', ''))
        if key not in seen:
            seen.add(key)
            unique_items.append(item)

    print("TOTAL unique rows:", len(unique_items))
    return {"vendor_name": vendor_name, "line_items": unique_items}

def get_wait_time(err: str) -> str:
    match = re.search(r'try again in ([^.]+)', err)
    return match.group(1) if match else "IN SOME TIME"