import os
import re
import zipfile
from xml.etree import ElementTree

import pandas as pd
from docx import Document

from services.ocr_service import OCRService
from services.table_extraction_service import TableExtractionService


class DocumentService:
    SPREADSHEET_EXTENSIONS = {".csv", ".xlsx", ".xls"}
    ATTACHMENT_EXTENSIONS = {".csv", ".xlsx", ".xls", ".pdf", ".docx", ".txt", ".ppt", ".pptx", ".png", ".jpg", ".jpeg"}

    def __init__(self, ocr_service: OCRService | None = None, table_extraction_service: TableExtractionService | None = None):
        self.ocr_service = ocr_service or OCRService()
        self.table_extraction_service = table_extraction_service or TableExtractionService()
        try:
            from PyPDF2 import PdfReader  # type: ignore
            self.PdfReader = PdfReader
        except Exception:
            self.PdfReader = None

    def load_csv(self, file_path: str) -> pd.DataFrame:
        return pd.read_csv(file_path)

    def load_excel(self, file_path: str) -> pd.DataFrame:
        return pd.read_excel(file_path)

    def _read_text_file(self, file_path: str) -> str:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as file_handle:
            return file_handle.read().strip()

    def _read_docx(self, file_path: str) -> str:
        document = Document(file_path)
        return "\n".join(paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip())

    def _read_pdf_native(self, file_path: str) -> str:
        if self.PdfReader is None:
            return ""

        reader = self.PdfReader(file_path)
        chunks = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                chunks.append(page_text.strip())
        return "\n".join(chunks)

    def _read_pptx(self, file_path: str) -> str:
        chunks = []
        with zipfile.ZipFile(file_path) as archive:
            slide_names = [name for name in archive.namelist() if name.startswith("ppt/slides/slide") and name.endswith(".xml")]
            for slide_name in sorted(slide_names):
                xml_text = archive.read(slide_name)
                root = ElementTree.fromstring(xml_text)
                texts = [node.text.strip() for node in root.iter() if node.text and node.text.strip()]
                if texts:
                    chunks.append(" ".join(texts))
        return "\n".join(chunks)

    def chunk_text(self, text: str, chunk_size: int = 900, overlap: int = 150) -> list[str]:
        cleaned = re.sub(r"\s+", " ", text or "").strip()
        if not cleaned:
            return []

        chunks = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + chunk_size)
            chunks.append(cleaned[start:end].strip())
            if end == len(cleaned):
                break
            start = max(start + chunk_size - overlap, start + 1)
        return [chunk for chunk in chunks if chunk]

    def detect_attachment_category(self, file_path: str) -> str:
        extension = os.path.splitext(file_path)[1].lower()
        if extension in self.SPREADSHEET_EXTENSIONS:
            return "spreadsheet"
        if extension == ".pdf":
            return "pdf"
        if extension == ".docx":
            return "document"
        if extension in {".ppt", ".pptx"}:
            return "presentation"
        if extension in {".png", ".jpg", ".jpeg"}:
            return "image"
        if extension == ".txt":
            return "text"
        return "attachment"

    def classify_document(self, file_name: str, preview: str, category: str) -> tuple[str, float]:
        combined = f"{file_name} {preview}".lower()
        if category == "spreadsheet" and "target" in combined:
            return "target_sheet", 0.88
        if category == "spreadsheet" and any(token in combined for token in ("sales", "revenue", "product", "region")):
            return "sales_spreadsheet", 0.92
        if category == "presentation":
            return "presentation_deck", 0.86
        if category == "pdf" and any(token in combined for token in ("invoice", "statement", "bill")):
            return "statement_pdf", 0.79
        if category == "document":
            return "notes_document", 0.74
        if category == "text":
            return "text_note", 0.64
        if category == "image":
            return "image_capture", 0.62
        return category, 0.55

    def extract_attachment(self, file_path: str) -> dict:
        extension = os.path.splitext(file_path)[1].lower()
        category = self.detect_attachment_category(file_path)
        extraction_method = "none"
        ocr_used = False
        tables = []
        warnings = []
        full_text = ""

        try:
            if extension == ".txt":
                full_text = self._read_text_file(file_path)
                extraction_method = "plain_text"
            elif extension == ".docx":
                full_text = self._read_docx(file_path)
                extraction_method = "docx_text"
            elif extension == ".pdf":
                full_text = self._read_pdf_native(file_path)
                extraction_method = "native_pdf_text" if full_text else "pdf_text_unavailable"
                tables = self.table_extraction_service.extract_tables_from_pdf(file_path)
                if not full_text and self.PdfReader is None:
                    warnings.append("Native PDF text extraction support is not installed in this environment.")
                if not tables and not self.table_extraction_service.is_available():
                    warnings.append("PDF table extraction support is not installed in this environment.")
                if len(full_text.strip()) < 120:
                    ocr_text = self.ocr_service.extract_text_from_pdf_images(file_path)
                    if ocr_text:
                        full_text = ocr_text
                        extraction_method = "ocr_pdf"
                        ocr_used = True
                    else:
                        warnings.append("PDF looks image-based but OCR fallback is unavailable.")
            elif extension == ".pptx":
                full_text = self._read_pptx(file_path)
                extraction_method = "pptx_text"
            elif extension == ".ppt":
                extraction_method = "ppt_binary_unsupported"
                warnings.append("Legacy PPT preview is limited. Save as PPTX for stronger extraction.")
            elif extension in self.SPREADSHEET_EXTENSIONS:
                if extension == ".csv":
                    preview_df = self.load_csv(file_path).head(8)
                else:
                    preview_df = self.load_excel(file_path).head(8)
                full_text = preview_df.to_csv(index=False)
                extraction_method = "spreadsheet_preview"
            elif self.ocr_service.detect_image_candidate(file_path):
                full_text = self.ocr_service.extract_text_from_image(file_path)
                extraction_method = "ocr_image" if full_text else "image_unreadable"
                ocr_used = bool(full_text)
                if not full_text:
                    warnings.append("Image OCR could not extract usable text.")

            if category == "image" and not self.ocr_service.is_available():
                warnings.append("OCR support is optional and is not installed in this environment.")
        except Exception as error:
            warnings.append(f"Extraction fallback used due to: {error}")

        preview = re.sub(r"\s+", " ", full_text).strip()[:1200]
        table_preview = self.table_extraction_service.summarize_tables(tables) if tables else ""
        if table_preview and table_preview not in preview:
            preview = f"{preview} {table_preview}".strip()[:1200]

        document_type, classification_confidence = self.classify_document(os.path.basename(file_path), preview, category)

        return {
            "preview": preview,
            "full_text": full_text,
            "chunks": self.chunk_text(f"{full_text}\n{table_preview}".strip()),
            "category": category,
            "document_type": document_type,
            "classification_confidence": classification_confidence,
            "extraction_method": extraction_method,
            "ocr_used": ocr_used,
            "table_count": len(tables),
            "tables": tables,
            "warnings": warnings,
        }
