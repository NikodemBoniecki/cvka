"""GET /resumes/{id}/pdf validates its template and encodes the print URL."""

from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.routers import resumes as resumes_router


@pytest.fixture
async def resume_id(isolated_db: Database, sample_resume: dict[str, Any]) -> str:
    resume = await isolated_db.create_resume(
        content="# Resume", processed_data=sample_resume, processing_status="ready"
    )
    return resume["resume_id"]


@pytest.mark.parametrize(
    "template", ["unknown", "modern&lang=xx", "modern#", "swiss-single?x=1"]
)
async def test_unknown_templates_are_rejected_before_rendering(
    resume_id: str, monkeypatch: pytest.MonkeyPatch, template: str
) -> None:
    render = AsyncMock(return_value=b"%PDF")
    monkeypatch.setattr(resumes_router, "render_resume_pdf", render)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            f"/api/v1/resumes/{resume_id}/pdf", params={"template": template}
        )

    assert response.status_code == 422
    render.assert_not_awaited()


async def test_print_url_carries_exactly_the_requested_settings(
    resume_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    render = AsyncMock(return_value=b"%PDF")
    monkeypatch.setattr(resumes_router, "render_resume_pdf", render)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            f"/api/v1/resumes/{resume_id}/pdf",
            params={
                "template": "startup-product",
                "compactMode": "true",
                "accentColor": "red",
                "lang": "pt-BR",
            },
        )

    assert response.status_code == 200, response.text
    url = urlsplit(render.await_args.args[0])
    assert url.path == f"/print/resumes/{resume_id}"
    query = parse_qs(url.query)
    assert query["template"] == ["startup-product"]
    assert query["compactMode"] == ["true"]
    assert query["accentColor"] == ["red"]
    assert query["lang"] == ["pt-BR"]
    assert all(len(values) == 1 for values in query.values())


async def test_print_url_uses_saved_accent_when_request_does_not_override_it(
    resume_id: str,
    isolated_db: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await isolated_db.save_template_settings(resume_id, {"accentColor": "green"})
    render = AsyncMock(return_value=b"%PDF")
    monkeypatch.setattr(resumes_router, "render_resume_pdf", render)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/v1/resumes/{resume_id}/pdf")

    assert response.status_code == 200
    query = parse_qs(urlsplit(render.await_args.args[0]).query)
    assert query["accentColor"] == ["green"]
