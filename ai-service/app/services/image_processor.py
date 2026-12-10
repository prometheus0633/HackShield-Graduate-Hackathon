import hashlib
import io
import re
import warnings
from dataclasses import dataclass

import cairosvg
import cv2
import imagehash
import numpy as np
from defusedxml import ElementTree
from PIL import Image, ImageOps, UnidentifiedImageError

from app.schemas.attributes import ImageMetadata
from app.schemas.errors import ServiceError

# Strict subset sufficient for the organizer SVGs. No CSS, resources, scripts, filters or use.
SVG_TAGS = {
    "svg",
    "g",
    "path",
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "text",
    "tspan",
    "title",
    "desc",
}
SVG_ATTRS = {
    "id",
    "xmlns",
    "width",
    "height",
    "viewBox",
    "role",
    "aria-labelledby",
    "x",
    "y",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "d",
    "points",
    "fill",
    "stroke",
    "stroke-width",
    "fill-opacity",
    "stroke-opacity",
    "opacity",
    "stroke-dasharray",
    "stroke-linecap",
    "stroke-linejoin",
    "font-family",
    "font-size",
    "font-weight",
    "text-anchor",
    "transform",
    "version",
}


def dimensions(width, height, settings):
    if width < 1 or height < 1 or width * height > settings.max_image_pixels:
        raise ServiceError("invalid_input", "Image dimensions exceed the supported limit.", 413)
    if max(width, height) > 30000:
        raise ServiceError("invalid_input", "Image dimension is excessive.", 413)


def svg_to_png(data, settings):
    try:
        if len(data) > 2_000_000:
            raise ValueError("SVG is too complex")
        root = ElementTree.fromstring(
            data, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
        nodes = list(root.iter())
        if root.tag != "{http://www.w3.org/2000/svg}svg" or len(nodes) > 5000:
            raise ValueError("Unsupported SVG root or complexity")
        for node in nodes:
            if node.tag.rsplit("}", 1)[-1] not in SVG_TAGS:
                raise ValueError("Unsafe SVG element")
            for key, value in node.attrib.items():
                if key not in SVG_ATTRS or re.search(r"url\s*\(|href|@|://|data:", value, re.I):
                    raise ValueError("Unsafe SVG attribute")

        def dimension(key):
            value = root.attrib.get(key, "")
            if not re.fullmatch(r"\d+(?:\.\d+)?(?:px)?", value):
                raise ValueError("SVG requires explicit numeric width and height")
            return int(float(value.removesuffix("px")))

        width, height = dimension("width"), dimension("height")
        dimensions(width, height, settings)
        ratio = min(1, settings.max_image_dimension / max(width, height))
        # Pass only the validated serialized tree; no filename/base URL or unsafe option.
        png = cairosvg.svg2png(
            bytestring=ElementTree.tostring(root),
            output_width=max(1, int(width * ratio)),
            output_height=max(1, int(height * ratio)),
        )
        return png, width, height
    except ServiceError:
        raise
    except Exception as exc:
        raise ServiceError(
            "invalid_input", "SVG is unsafe, malformed or unsupported.", 422
        ) from exc


@dataclass
class ProcessedImage:
    png: bytes
    image: Image.Image
    metadata: ImageMetadata


def process(data, settings, allow_svg=True):
    original = data
    stripped = data.lstrip()
    is_svg = stripped.startswith((b"<svg", b"<?xml", b"<!DOCTYPE"))
    svg_size = None
    if is_svg:
        if not allow_svg:
            raise ServiceError("invalid_input", "SVG document OCR is unsupported.", 415)
        data, width, height = svg_to_png(data, settings)
        svg_size = (width, height)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as opened:
                fmt = "svg" if is_svg else str(opened.format).lower()
                if fmt not in {"jpeg", "png", "webp", "svg"}:
                    raise ServiceError("invalid_input", "Unsupported image format.", 415)
                dimensions(*opened.size, settings)
                opened.load()
                oriented = ImageOps.exif_transpose(opened)
                rgba = oriented.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
        width, height = svg_size or rgb.size
        # Hash oriented full decoded raster before model resizing (SVG uses bounded rendering).
        phash = str(imagehash.phash(rgb))
        rgb.thumbnail((settings.max_image_dimension, settings.max_image_dimension))
        gray = np.asarray(rgb.convert("L"))
        variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        quality = "poor" if min(rgb.size) < 128 or variance < 10 else "acceptable"
        output = io.BytesIO()
        rgb.save(output, format="PNG")
        return ProcessedImage(
            output.getvalue(),
            rgb,
            ImageMetadata(
                sha256=hashlib.sha256(original).hexdigest(),
                perceptual_hash=phash,
                image_width=width,
                image_height=height,
                processed_width=rgb.width,
                processed_height=rgb.height,
                original_format=fmt,
                image_quality=quality,
                blur_laplacian_variance=variance,
            ),
        )
    except ServiceError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ServiceError("invalid_input", "Image is corrupted or unreadable.", 422) from exc
