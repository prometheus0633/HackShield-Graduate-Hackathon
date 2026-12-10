import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services.ocr import available, extract_text


def test_native_tesseract_when_installed(settings):
    if not available(settings.ocr_languages):
        pytest.skip("Native Tesseract and configured language packs are not installed")
    image = Image.new("RGB", (1600, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("DejaVuSans.ttf", 60)
    draw.text((40, 80), "Total: 1850 EUR", font=font, fill="black")
    assert "1850" in extract_text(image, settings)


@pytest.mark.parametrize("file_format", ["PNG", "JPEG", "PDF"])
def test_native_scanned_document_endpoint(settings, client, file_format):
    import io

    import pymupdf

    if not available(settings.ocr_languages):
        pytest.skip("Native Tesseract and configured language packs are not installed")
    image = Image.new("RGB", (1600, 600), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("DejaVuSans.ttf", 42)
    for index, line in enumerate(
        [
            "DOCUMENT SYNTHETIQUE - DEVIS",
            "Reference: DEV-OCR-001",
            "Zone: aile avant gauche",
            "Montant total TTC: 1850 EUR",
            "Date du devis: 2026-11-18",
        ]
    ):
        draw.text((40, 40 + index * 100), line, font=font, fill="black")
    stream = io.BytesIO()
    image.save(stream, "PNG" if file_format == "PDF" else file_format)
    data = stream.getvalue()
    if file_format == "PDF":
        with pymupdf.open() as document:
            page = document.new_page(width=800, height=300)
            page.insert_image(page.rect, stream=data)
            data = document.tobytes()
    response = client.post(
        "/extract/document",
        data={"claim_id": "OCR-001", "attachment_id": "scan", "document_type": "repair_estimate"},
        files={"file": ("scan." + file_format.lower(), data)},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "success"
    assert result["metrics"]["extraction_method"] == "ocr"
    amounts = [
        e for e in result["evidences"] if e["attributes"]["evidence_type"] == "repair_amount"
    ]
    assert len(amounts) == 1 and amounts[0]["attributes"]["repair_amount_eur"] == 1850
    assert amounts[0]["attributes"]["provenance"]["page"] == 1
    assert any(e["attributes"].get("document_date") == "2026-11-18" for e in result["evidences"])
