"""PDF text extraction — invoice pages only, page-numbered output for chunking."""
import logging

logger = logging.getLogger("apex.pdf_extractor")

INVOICE_KEYWORDS = [
    "invoice", "commercial invoice", "bill to", "ship to",
    "invoice date", "purchase order", "unit price", "ext. price",
    "item no", "material no", "amount", "quantity",
]

SKIP_PAGE_KEYWORDS = [
    "terms of sale", "terms and conditions", "limited warranty",
    "indemnification", "dispute resolution", "miscellaneous",
    "air waybill", "packing list", "certificate of conformance",
    "shipper certifies", "conditions of contract", "delivery order",
]

LINE_ITEM_KEYWORDS = [
    "unit price", "unit value", "qty", "quantity",
    "extended price", "extended value", "qty uom",
]


def _is_invoice_page(text: str) -> bool:
    lo = text.lower()
    if any(kw in lo for kw in SKIP_PAGE_KEYWORDS):
        return False
    if any(kw in lo for kw in LINE_ITEM_KEYWORDS):
        return True
    return any(kw in lo for kw in INVOICE_KEYWORDS)


def extract_text_from_pdf(pdf_file) -> str:
    """
    Returns page-numbered text for invoice pages only.
    Each page prefixed with '--- PAGE N ---' for downstream chunking.
    """
    text = ""
    included = 0
    try:
        import pdfplumber
        with pdfplumber.open(pdf_file) as pdf:
            for i, page in enumerate(pdf.pages[:15]):
                t = page.extract_text() or ""
                if not t.strip():
                    continue
                if _is_invoice_page(t):
                    text += f"\n--- PAGE {i + 1} ---\n{t}\n"
                    included += 1
                    logger.debug("Page %d: included (%d chars)", i + 1, len(t))
                else:
                    logger.debug("Page %d: skipped", i + 1)
        if text.strip():
            logger.info("Extracted %d invoice page(s)", included)
            return text
    except Exception as e:
        logger.warning("pdfplumber failed, trying PyPDF2: %s", e)

    # Fallback: plain PyPDF2 without page filtering
    try:
        import PyPDF2
        if hasattr(pdf_file, "seek"):
            pdf_file.seek(0)
        reader = PyPDF2.PdfReader(pdf_file)
        for i, page in enumerate(reader.pages):
            t = page.extract_text() or ""
            if t.strip():
                text += f"\n--- PAGE {i + 1} ---\n{t}\n"
    except Exception as e:
        logger.error("PyPDF2 fallback also failed: %s", e)

    return text
