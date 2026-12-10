import io

import pymupdf
import pytest
from PIL import Image

from app.agents.document_agent import extract
from app.config import REPO_ROOT
from app.providers.base import Provider
from app.schemas.errors import ServiceError
from app.services import ocr
from app.services.document_parser import parse
from app.services.image_processor import process, svg_to_png


def raster(size=(320, 240), fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", size, "blue").save(out, format=fmt)
    return out.getvalue()


def pdf_bytes(text=None):
    with pymupdf.open() as doc:
        page = doc.new_page()
        if text:
            page.insert_text((50, 50), text)
        return doc.tobytes()


def test_txt_and_pdf(settings):
    text = (REPO_ROOT / "data/sample-claim/repair-estimate.txt").read_bytes()
    provider = Provider(settings)
    for data, expected_format in [(text, "txt"), (pdf_bytes(text.decode()), "pdf")]:
        parsed = parse(data, settings)
        assert parsed.original_format == expected_format
        result = extract("c", "att", "repair_estimate", data, settings, provider)
        assert result.status == "success"
        amount = next(
            e for e in result.evidences if e.attributes["evidence_type"] == "repair_amount"
        )
        assert amount.attributes["repair_amount_eur"] == 1850
        assert amount.attributes["quote"] == "Montant total TTC: 1850 EUR"
        assert "#page=1&L5" in amount.source_ref
    provider.close()


def test_no_amount_and_non_eur(settings):
    provider = Provider(settings)
    result = extract(
        "c", "att", "repair_estimate", b"Reference: X\nVehicle: Example", settings, provider
    )
    assert result.status == "partial"
    assert any(e.code == "extraction_failed" for e in result.errors)
    result = extract("c", "att", "invoice", b"Total: 2,500.00 USD", settings, provider)
    assert result.evidences[0].attributes["repair_amount_eur"] is None
    assert result.evidences[0].attributes["amount"] == 2500
    provider.close()


def test_ocr_mock_and_unavailable(settings, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda languages: True)
    monkeypatch.setattr(ocr.pytesseract, "image_to_string", lambda *a, **kw: "Total: 1850 EUR")
    assert parse(pdf_bytes(), settings).pages[0].method == "ocr"
    assert parse(raster(), settings).pages[0].text == "Total: 1850 EUR"
    monkeypatch.setattr(ocr, "available", lambda languages: False)
    assert parse(pdf_bytes(), settings).errors[0].code == "ocr_unavailable"
    monkeypatch.setattr(ocr, "available", lambda languages: True)

    def failed(*args, **kwargs):
        raise RuntimeError("timeout")

    monkeypatch.setattr(ocr.pytesseract, "image_to_string", failed)
    assert parse(pdf_bytes(), settings).errors[0].code == "extraction_failed"


def test_pdf_limits_and_password(settings):
    settings.max_pdf_pages = 1
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page()
        data = doc.tobytes()
    with pytest.raises(ServiceError, match="page count"):
        parse(data, settings)
    with pymupdf.open() as doc:
        doc.new_page()
        data = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="password"
        )
    with pytest.raises(ServiceError, match="Password"):
        parse(data, settings)
    with pytest.raises(ServiceError):
        parse(b"%PDF-broken", settings)


@pytest.mark.parametrize(
    "fragment",
    [
        "<script>alert(1)</script>",
        '<image href="https://example.com/x"/>',
        '<use href="file:///etc/passwd"/>',
        '<rect fill="url(http://example.com)"/>',
        '<style>@import "file:///etc/passwd";</style>',
        "<foreignObject/>",
        '<rect onclick="x()"/>',
        '<g style="fill:red"/>',
    ],
)
def test_svg_security(settings, fragment):
    prefix = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
    data = (prefix + fragment + "</svg>").encode()
    with pytest.raises(ServiceError):
        svg_to_png(data, settings)


def test_entity_rejected(settings):
    data = b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>'
    with pytest.raises(ServiceError):
        svg_to_png(data, settings)


def test_organizer_svg_and_hashes(settings):
    data = (REPO_ROOT / "data/sample-claim/damage-left-side.svg").read_bytes()
    first, second = process(data, settings), process(data, settings)
    assert first.metadata.original_format == "svg"
    assert first.metadata.image_width == 1200
    assert first.metadata.sha256 == second.metadata.sha256
    assert first.metadata.perceptual_hash == second.metadata.perceptual_hash
    assert len(first.metadata.perceptual_hash) == 16
    assert first.png.startswith(b"\x89PNG")


def test_resize_and_limits(settings):
    settings.max_image_dimension = 400
    image = process(raster((1200, 600)), settings)
    assert image.image.size == (400, 200)
    settings.max_image_pixels = 100
    with pytest.raises(ServiceError):
        process(raster(), settings)


@pytest.mark.parametrize("data", [b"broken", b"\x89PNG\r\n\x1a\nnot image", b"GIF89a\x00"])
def test_corrupt_images(settings, data):
    with pytest.raises(ServiceError):
        process(data, settings)


def test_no_damage_statement_does_not_become_damage(settings):
    provider = Provider(settings)
    result = extract(
        "c", "att", "estimate", b"Zone: front bumper, no damage\nTotal: 0 EUR", settings, provider
    )
    assert not any(e.attributes["evidence_type"] == "repair_details" for e in result.evidences)
    provider.close()
