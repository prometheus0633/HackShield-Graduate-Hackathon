from dataclasses import dataclass

import pymupdf
from PIL import Image

from app.schemas.errors import ServiceError
from app.services import ocr
from app.services.image_processor import dimensions, process


@dataclass
class Page:
    number: int
    text: str
    method: str


@dataclass
class ParsedDocument:
    original_format: str
    pages: list[Page]
    errors: list[ServiceError]


def parse(data, settings):
    pages, errors = [], []
    if data.startswith(b"%PDF-"):
        fmt = "pdf"
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise ServiceError(
                        "invalid_input", "Password-protected PDF is unsupported.", 422
                    )
                if len(doc) > settings.max_pdf_pages:
                    raise ServiceError("invalid_input", "PDF page count exceeds limit.", 413)
                for number, page in enumerate(doc, 1):
                    text = page.get_text("text", sort=True)
                    method = "digital_pdf"
                    if len("".join(text.split())) < 15:
                        try:
                            width, height = int(page.rect.width * 2), int(page.rect.height * 2)
                            dimensions(width, height, settings)
                            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                            image = Image.frombytes(
                                "RGB", (pixmap.width, pixmap.height), pixmap.samples
                            )
                            text, method = ocr.extract_text(image, settings), "ocr"
                        except ServiceError as exc:
                            errors.append(exc)
                    pages.append(Page(number, text, method))
        except ServiceError:
            raise
        except (RuntimeError, ValueError) as exc:
            raise ServiceError("invalid_input", "PDF is corrupted or unreadable.", 422) from exc
    elif data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        image = process(data, settings, allow_svg=False)
        fmt = image.metadata.original_format
        try:
            pages.append(Page(1, ocr.extract_text(image.image, settings), "ocr"))
        except ServiceError as exc:
            errors.append(exc)
    else:
        fmt = "txt"
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ServiceError(
                "invalid_input", "Expected UTF-8 TXT, PDF, PNG or JPEG.", 415
            ) from exc
        if any(ord(c) < 32 and c not in "\n\r\t" for c in text) or text.lstrip().startswith("<"):
            raise ServiceError("invalid_input", "Unsupported document content.", 415)
        pages.append(Page(1, text, "text"))
    if sum(len(page.text) for page in pages) > settings.max_text_chars:
        raise ServiceError("invalid_input", "Extracted text exceeds limit.", 413)
    if not any(p.text.strip() for p in pages):
        errors.append(ServiceError("extraction_failed", "No usable document text."))
    return ParsedDocument(fmt, pages, errors)
