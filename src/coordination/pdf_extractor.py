from __future__ import annotations

from io import BytesIO


def extract_text_from_pdf_bytes(data: bytes, max_pages: int = 5) -> str:
    text = ""
    try:
        from pypdf import PdfReader
    except Exception:
        PdfReader = None

    if PdfReader:
        try:
            reader = PdfReader(BytesIO(data), strict=False)
            for idx, page in enumerate(reader.pages):
                if idx >= max_pages:
                    break
                page_text = page.extract_text() or ""
                text += page_text + "\n"
        except Exception as exc:
            print(f"[pdf] pypdf extraction failed: {exc}")
            text = ""

    if text.strip():
        return text.strip()

    # OCR fallback for scanned PDFs (optional dependencies)
    try:
        from pdf2image import convert_from_bytes
        import pytesseract
    except Exception as exc:
        print(f"[pdf] OCR dependencies not available: {exc}")
        return ""

    try:
        print("[pdf] no extractable text found, attempting OCR")
        images = convert_from_bytes(data, first_page=1, last_page=max_pages)
    except Exception as exc:
        print(f"[pdf] pdf2image conversion failed: {exc}")
        return ""

    ocr_text = ""
    for img in images:
        try:
            ocr_text += pytesseract.image_to_string(img) + "\n"
        except Exception as exc:
            print(f"[pdf] pytesseract failed on page: {exc}")
            continue
    if ocr_text.strip():
        print(f"[pdf] OCR extracted {len(ocr_text.strip())} chars")
    else:
        print("[pdf] WARNING: OCR completed but extracted no text (image quality issue or blank page?)")
    return ocr_text.strip()
