"""AI client for PDF extraction — multi-model Groq with chunking, validation, dedup."""
import json
import logging
import re

from services.pdf_extractor.config import EXTRACT_PROMPT, MODELS, get_groq_client

logger = logging.getLogger("apex.pdf_extractor")

SKIP_KEYWORDS = [
    "Freight Payment", "Ship Method", "Gross Weight", "Net Weight",
    "No. of Pack", "Customer pick-up", "CERTIFIED TRUE", "RECEIVED BY",
    "Export HTS", "Import HTS", "US ECCN", "HAZ CLASS", "R/N NBR", "EAR99",
]

PAGES_PER_CHUNK = 4  # pages per LLM call (1-page overlap between chunks)


# ── Text utilities ────────────────────────────────────────────────────────────

def _smart_trim(text: str, max_chars: int = 12000) -> str:
    lines = []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            continue
        if any(kw in s for kw in SKIP_KEYWORDS):
            continue
        if len(s) > 400:  # long legal/boilerplate lines
            continue
        lines.append(s)
    return "\n".join(lines)[:max_chars]


def _fix_incomplete_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        last = raw.rfind("},")
        if last != -1:
            raw = raw[: last + 1] + "\n  ]\n}"
            return json.loads(raw)
        raise


def _clean_number(val) -> str:
    if not val:
        return ""
    val = str(val).strip().replace(" ", "")
    if "," in val and "." in val:
        if val.index(",") < val.index("."):
            val = val.replace(",", "")
        else:
            val = val.replace(".", "").replace(",", ".")
    elif "," in val:
        parts = val.split(",")
        if len(parts[-1]) == 3:
            val = val.replace(",", "")
        else:
            val = val.replace(",", ".")
    return val


# ── Row validation ────────────────────────────────────────────────────────────

def _validate_rows(items: list) -> list:
    fixed = []
    for row in items:
        if not isinstance(row, dict):
            continue
        if not row.get("description") and not row.get("model_item_no") and not row.get("qty"):
            continue

        # Strip customer part markers from description
        desc = row.get("description", "") or ""
        for marker in ["Customer Part#:", "Customer Part:", "Cust Part#:"]:
            if marker in desc:
                desc = desc[: desc.index(marker)].strip()
        row["description"] = desc

        # Detect swapped unit_price / amount
        try:
            qty = float(_clean_number(str(row.get("qty", "") or "")))
            up = float(_clean_number(str(row.get("unit_price", "") or "")))
            amt = float(_clean_number(str(row.get("amount", "") or "")))
            if qty > 0 and up > 0 and amt > 0:
                calc = round(qty * up, 2)
                if abs(calc - amt) > 1:
                    calc2 = round(qty * amt, 2)
                    if abs(calc2 - up) < 1:
                        row["unit_price"], row["amount"] = row["amount"], row["unit_price"]
                        logger.debug("Fixed price/amount swap on line %s", row.get("line_no"))
            row["unit_price"] = _clean_number(str(row.get("unit_price", "") or ""))
            row["amount"] = _clean_number(str(row.get("amount", "") or ""))
        except (ValueError, TypeError):
            pass

        fixed.append(row)
    return fixed


# ── Core AI call ──────────────────────────────────────────────────────────────

def call_ai(text: str) -> dict:
    """
    Extracts invoice line items from text.
    Returns {'vendor_name': str, 'line_items': list[dict]}.
    Falls back to regex extraction if Groq is unavailable.
    """
    client = get_groq_client()
    if not client:
        logger.warning("GROQ_API_KEY not set — using regex fallback")
        return _regex_fallback(text)
    return _call_groq(client, text)


def _call_groq(client, text: str) -> dict:
    # Split on page markers and build overlapping chunks
    pages = [p.strip() for p in re.split(r"--- PAGE \d+ ---", text) if p.strip()]
    if not pages:
        pages = [text]

    chunks, i = [], 0
    while i < len(pages):
        chunks.append("\n\n".join(pages[i: i + PAGES_PER_CHUNK]))
        i += PAGES_PER_CHUNK - 1
        if i >= len(pages):
            break

    all_items = []
    vendor_name = "Unknown"
    invoice_no = invoice_date = po_no = ""

    for idx, chunk in enumerate(chunks):
        useful = _smart_trim(chunk)

        # Inject header context into continuation chunks so the model stays coherent
        if idx > 0 and invoice_no:
            header = (
                f"[HEADER] Invoice No: {invoice_no}, "
                f"Date: {invoice_date}, PO: {po_no}\n\n"
            )
            useful = header + useful

        prompt = EXTRACT_PROMPT.replace("{text}", useful)
        logger.debug("Chunk %d/%d — %d chars", idx + 1, len(chunks), len(useful))

        success = False
        last_err = None
        for model in MODELS:
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=4000,
                )
                raw = resp.choices[0].message.content.strip()
                if not raw:
                    continue
                raw = re.sub(r"^```[\w]*\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
                data = _fix_incomplete_json(raw)

                items = [r for r in data.get("line_items", []) if isinstance(r, dict)]
                if idx == 0:
                    vendor_name = data.get("vendor_name", "Unknown") or "Unknown"
                    if items:
                        invoice_no = items[0].get("invoice_no", "")
                        invoice_date = items[0].get("invoice_date", "")
                        po_no = items[0].get("po_no", "")

                items = _validate_rows(items)
                all_items.extend(items)
                logger.info("Chunk %d: %d rows (running total %d)", idx + 1, len(items), len(all_items))
                success = True
                break

            except Exception as e:
                err = str(e)
                if "429" in err:
                    logger.warning("Rate-limited on %s, trying next model", model)
                elif "413" in err:
                    logger.warning("Payload too large on %s, trying next model", model)
                else:
                    logger.warning("Error on %s: %s", model, err[:120])
                last_err = e

        if not success and last_err and not all_items:
            raise last_err

    # Deduplicate by (line_no, model_item_no)
    seen, unique = set(), []
    for item in all_items:
        key = (item.get("line_no", ""), item.get("model_item_no", ""))
        if key not in seen:
            seen.add(key)
            unique.append(item)

    logger.info("Total unique rows: %d | vendor: %s", len(unique), vendor_name)
    return {"vendor_name": vendor_name, "line_items": unique}


# ── Regex fallback ────────────────────────────────────────────────────────────

def _regex_fallback(text: str) -> dict:
    row = {f: None for f in ["invoice_no", "invoice_date", "po_no", "line_no",
                              "model_item_no", "description", "qty",
                              "unit_price", "amount", "coo"]}
    m = re.search(r"invoice\s*(?:no|number|#)[:\s]+([A-Z0-9\-/]+)", text, re.IGNORECASE)
    if m:
        row["invoice_no"] = m.group(1).strip()
    m = re.search(r"invoice\s*date[:\s]+(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text, re.IGNORECASE)
    if m:
        row["invoice_date"] = m.group(1).strip()
    m = re.search(r"total\s*(?:amount)?[:\s₹Rs.]+(\d[\d,]*\.?\d*)", text, re.IGNORECASE)
    if m:
        row["amount"] = _clean_number(m.group(1))
    return {"vendor_name": "Unknown", "line_items": [row]}
