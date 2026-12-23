"""Image extraction and WebP normalization for uploaded CVs."""

import base64
import io
import zipfile

import pytest
from docx import Document
from PIL import Image, ImageDraw

from app.services.resume_photo import extract_resume_photo


def _image_bytes(
    size: tuple[int, int], image_format: str = "JPEG", *, exif_orientation: int = 1
) -> bytes:
    image = Image.new("RGB", size, color=(30, 120, 210))
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (size[0] * 0.2, size[1] * 0.08, size[0] * 0.8, size[1] * 0.55),
        fill=(220, 170, 140),
    )
    draw.rectangle(
        (size[0] * 0.1, size[1] * 0.58, size[0] * 0.9, size[1] * 0.98),
        fill=(20, 40, 70),
    )
    output = io.BytesIO()
    exif = Image.Exif()
    exif[274] = exif_orientation
    image.save(output, format=image_format, exif=exif)
    return output.getvalue()


def _docx_with_images(*images: bytes) -> bytes:
    document = Document()
    for image in images:
        document.add_picture(io.BytesIO(image))
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _decoded_photo(photo: dict[str, object]) -> Image.Image:
    data_url = str(photo["dataUrl"])
    assert data_url.startswith("data:image/webp;base64,")
    image_bytes = base64.b64decode(data_url.partition(",")[2])
    return Image.open(io.BytesIO(image_bytes))


def test_extracts_docx_portrait_and_applies_exif_orientation() -> None:
    source = _docx_with_images(
        _image_bytes((1200, 800), exif_orientation=6),
        _image_bytes((1800, 900)),
    )

    photo = extract_resume_photo(source, "resume.docx")

    assert photo is not None
    assert photo["size"] == "portrait"
    assert _decoded_photo(photo).size == (800, 1200)


def test_extracts_largest_portrait_like_docx_image() -> None:
    source = _docx_with_images(
        _image_bytes((200, 300)),
        _image_bytes((800, 1200)),
        _image_bytes((1600, 900)),
    )

    photo = extract_resume_photo(source, "resume.docx")

    assert photo is not None
    assert _decoded_photo(photo).size == (800, 1200)


def test_docx_without_a_portrait_candidate_has_no_photo() -> None:
    source = _docx_with_images(_image_bytes((1600, 900)))

    assert extract_resume_photo(source, "resume.docx") is None


@pytest.mark.parametrize("image_format", ["HEIF", "AVIF"])
def test_extracts_heif_and_avif_docx_media(image_format: str) -> None:
    image = Image.new("RGB", (320, 400), color=(200, 80, 90))
    media = io.BytesIO()
    image.save(media, format=image_format)
    base = _docx_with_images(_image_bytes((320, 400)))
    source_stream = io.BytesIO(base)
    output_stream = io.BytesIO()
    with (
        zipfile.ZipFile(source_stream) as source,
        zipfile.ZipFile(output_stream, "w", zipfile.ZIP_DEFLATED) as output,
    ):
        for member in source.infolist():
            data = source.read(member.filename)
            if member.filename.startswith("word/media/"):
                data = media.getvalue()
            output.writestr(member, data)
    source = output_stream.getvalue()

    photo = extract_resume_photo(source, "resume.docx")

    assert photo is not None
    assert _decoded_photo(photo).size == (320, 400)


def test_normalized_photo_stays_within_output_budget() -> None:
    noisy = Image.effect_noise((1800, 2200), 90).convert("RGB")
    source = io.BytesIO()
    noisy.save(source, format="JPEG", quality=94)
    document = _docx_with_images(source.getvalue())

    photo = extract_resume_photo(document, "resume.docx")

    assert photo is not None
    decoded = _decoded_photo(photo)
    assert max(decoded.size) > 900
    assert len(base64.b64decode(str(photo["dataUrl"]).partition(",")[2])) <= 350_000
