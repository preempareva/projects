import os


class OCRService:
    def __init__(self):
        try:
            import pytesseract  # type: ignore
            self.pytesseract = pytesseract
        except Exception:
            self.pytesseract = None

        try:
            from pdf2image import convert_from_path  # type: ignore
            self.convert_from_path = convert_from_path
        except Exception:
            self.convert_from_path = None

        try:
            from PIL import Image  # type: ignore
            self.Image = Image
        except Exception:
            self.Image = None

    def is_available(self) -> bool:
        return self.pytesseract is not None and self.Image is not None

    def extract_text_from_image(self, image_path: str) -> str:
        if not self.is_available():
            return ""

        try:
            image = self.Image.open(image_path)
            text = self.pytesseract.image_to_string(image)
            return text.strip()
        except Exception:
            return ""

    def extract_text_from_pdf_images(self, pdf_path: str, max_pages: int = 4) -> str:
        if not self.is_available() or self.convert_from_path is None:
            return ""

        try:
            pages = self.convert_from_path(pdf_path, first_page=1, last_page=max_pages)
        except Exception:
            return ""

        chunks = []
        for page in pages:
            try:
                text = self.pytesseract.image_to_string(page)
            except Exception:
                text = ""
            if text.strip():
                chunks.append(text.strip())

        return "\n".join(chunks)

    def detect_image_candidate(self, file_path: str) -> bool:
        extension = os.path.splitext(file_path)[1].lower()
        return extension in {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp"}
