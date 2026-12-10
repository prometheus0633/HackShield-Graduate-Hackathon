import shutil
from functools import lru_cache

import pytesseract

from app.schemas.errors import ServiceError


@lru_cache(maxsize=8)
def available(languages="eng+fra"):
    if not shutil.which("tesseract"):
        return False
    try:
        return set(languages.split("+")).issubset(pytesseract.get_languages(config=""))
    except (OSError, RuntimeError):
        return False


def extract_text(image, settings):
    if not available(settings.ocr_languages):
        raise ServiceError("ocr_unavailable", "Install Tesseract and configured language packs.")
    try:
        return pytesseract.image_to_string(
            image, lang=settings.ocr_languages, timeout=settings.request_timeout_seconds
        )
    except (RuntimeError, pytesseract.TesseractError) as exc:
        raise ServiceError("extraction_failed", "OCR failed or exceeded its time limit.") from exc
