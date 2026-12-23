"""Extract and normalize the most likely portrait from an uploaded CV."""

from __future__ import annotations

import base64
import io
import logging
import warnings
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from pypdfium2 import raw as pdfium_raw

logger = logging.getLogger(__name__)
register_heif_opener()

MAX_PHOTO_OUTPUT_BYTES = 350_000
MAX_PHOTO_SOURCE_PIXELS = 40_000_000
MAX_PHOTO_CANDIDATES = 512
MAX_DOCX_MEDIA_BYTES = 64 * 1024 * 1024
MAX_PHOTO_PAGES = 100
PORTRAIT_RATIO_MIN = 0.48
PORTRAIT_RATIO_MAX = 1.15


def extract_resume_photo(content: bytes, filename: str) -> dict[str, Any] | None:
    """Return normalized WebP settings for the largest portrait-like image.

    PDF images are rasterized through PDFium with their PDF placement transforms
    applied. DOCX image parts are decoded directly. Unsupported or malformed
    images are skipped so a photo problem never blocks text extraction.
    """
    extension = Path(filename).suffix.casefold()
    try:
        if extension == ".pdf":
            image = _extract_pdf_photo(content)
        elif extension == ".docx":
            image = _extract_docx_photo(content)
        else:
            return None
        return _photo_settings(image) if image is not None else None
    except Exception:
        logger.exception("Could not extract a portrait from uploaded CV %s", filename)
        return None


def _is_portrait_ratio(width: int, height: int) -> bool:
    if width <= 0 or height <= 0:
        return False
    ratio = width / height
    return PORTRAIT_RATIO_MIN <= ratio <= PORTRAIT_RATIO_MAX


def _open_image(data: bytes) -> Image.Image | None:
    if not data:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                width, height = source.size
                if (
                    width <= 0
                    or height <= 0
                    or width * height > MAX_PHOTO_SOURCE_PIXELS
                ):
                    return None
                source.load()
                image = ImageOps.exif_transpose(source)
                image.load()
                if not _is_portrait_ratio(image.width, image.height):
                    return None
                return image.copy()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _docx_image_parts(content: bytes) -> Iterable[bytes]:
    """Yield embedded image data from a bounded DOCX package."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
        if len(members) > 1024:
            return
        total_bytes = 0
        for member in members:
            name = member.filename.casefold()
            if not name.startswith("word/media/") or member.is_dir():
                continue
            if member.file_size > 16 * 1024 * 1024:
                continue
            if total_bytes + member.file_size > MAX_DOCX_MEDIA_BYTES:
                return
            try:
                data = archive.read(member)
                total_bytes += len(data)
                yield data
            except (OSError, RuntimeError, zipfile.BadZipFile):
                continue


def _extract_docx_photo(content: bytes) -> Image.Image | None:
    best: tuple[int, Image.Image] | None = None
    for index, data in enumerate(_docx_image_parts(content)):
        if index >= MAX_PHOTO_CANDIDATES:
            break
        image = _open_image(data)
        if image is None:
            continue
        area = image.width * image.height
        if best is None or area > best[0]:
            if best is not None:
                best[1].close()
            best = (area, image)
        else:
            image.close()
    return best[1] if best is not None else None


def _extract_pdf_photo(content: bytes) -> Image.Image | None:
    best: tuple[int, Image.Image] | None = None
    total_objects = 0
    document = pdfium.PdfDocument(content)
    try:
        for page_index in range(min(len(document), MAX_PHOTO_PAGES)):
            page = document[page_index]
            page_candidates: list[tuple[int, Any]] = []
            try:
                for image_object in page.get_objects(
                    filter=[pdfium_raw.FPDF_PAGEOBJ_IMAGE]
                ):
                    total_objects += 1
                    if total_objects > MAX_PHOTO_CANDIDATES:
                        break
                    width, height = image_object.get_px_size()
                    if (
                        width <= 0
                        or height <= 0
                        or width * height > MAX_PHOTO_SOURCE_PIXELS
                    ):
                        continue
                    bounds = image_object.get_bounds()
                    visible_width = abs(bounds[2] - bounds[0])
                    visible_height = abs(bounds[3] - bounds[1])
                    if _is_portrait_ratio(
                        round(visible_width * 1000), round(visible_height * 1000)
                    ):
                        page_candidates.append((width * height, image_object))

                for area, image_object in sorted(
                    page_candidates, key=lambda candidate: candidate[0], reverse=True
                ):
                    try:
                        bitmap = image_object.get_bitmap(
                            render=True, scale_to_original=True
                        )
                        image = ImageOps.exif_transpose(bitmap.to_pil()).copy()
                        if _is_portrait_ratio(image.width, image.height):
                            if best is None or area > best[0]:
                                if best is not None:
                                    best[1].close()
                                best = (area, image)
                            else:
                                image.close()
                            break
                        image.close()
                    except Exception:
                        logger.debug(
                            "Skipping an unreadable embedded PDF image",
                            exc_info=True,
                        )
            finally:
                page.close()
            if total_objects > MAX_PHOTO_CANDIDATES:
                break
    finally:
        document.close()

    return best[1] if best is not None else None


def _photo_settings(image: Image.Image) -> dict[str, Any] | None:
    image = ImageOps.exif_transpose(image)
    if image.width * image.height > MAX_PHOTO_SOURCE_PIXELS:
        return None

    icc_profile = (
        image.info.get("icc_profile") if image.mode in {"RGB", "RGBA"} else None
    )
    if image.mode not in {"RGB", "RGBA"}:
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")

    output = io.BytesIO()
    image.save(output, format="WEBP", lossless=True, method=6, icc_profile=icc_profile)
    normalized = output.getvalue()
    if len(normalized) > MAX_PHOTO_OUTPUT_BYTES:
        quality = 0.9
        for _ in range(72):
            output = io.BytesIO()
            image.save(
                output,
                format="WEBP",
                quality=round(quality * 100),
                method=6,
                icc_profile=icc_profile,
            )
            normalized = output.getvalue()
            if len(normalized) <= MAX_PHOTO_OUTPUT_BYTES:
                break
            if quality > 0.66:
                quality = max(0.64, quality - 0.04)
            else:
                # Preserve source pixel dimensions while lossy WebP can meet
                # the budget. Resize only when compression alone is insufficient.
                image = image.resize(
                    (
                        max(1, round(image.width * 0.8)),
                        max(1, round(image.height * 0.8)),
                    ),
                    Image.Resampling.LANCZOS,
                )
                quality = 0.86
    if normalized is None or len(normalized) > MAX_PHOTO_OUTPUT_BYTES:
        return None

    crop = {"zoom": 1.0, "cropX": 0.0, "cropY": 0.0}
    data_url = "data:image/webp;base64," + base64.b64encode(normalized).decode("ascii")
    return {
        "dataUrl": data_url,
        "size": "portrait",
        "zoom": crop["zoom"],
        "cropX": crop["cropX"],
        "cropY": crop["cropY"],
        "crops": {"square": crop, "portrait": crop},
    }
