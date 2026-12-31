"""The job search importer exposes queue-ready offer links to the frontend."""

from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.tenancy import reset_tenant_id, set_tenant_id


@pytest.fixture
def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_import_search_returns_all_offer_summaries(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import_search = AsyncMock(
        return_value={
            "total_count": 1,
            "offers": [
                {
                    "source_url": "https://www.olx.pl/oferta/praca/it-support.html",
                    "role": "IT Support",
                    "company": "Example",
                    "location": "Poznań",
                    "summary": "Wsparcie użytkowników i wdrażanie oprogramowania.",
                }
            ],
        }
    )
    monkeypatch.setattr("app.routers.jobs.import_job_search", import_search)

    async with client:
        response = await client.post(
            "/api/v1/jobs/import-search",
            json={"url": "https://www.olx.pl/praca/informatyka/poznan/"},
        )

    assert response.status_code == 200
    assert response.json()["total_count"] == 1
    assert response.json()["offers"][0]["role"] == "IT Support"
    assert response.json()["offers"][0]["already_in_cvka"] is False
    import_search.assert_awaited_once_with(
        "https://www.olx.pl/praca/informatyka/poznan/"
    )


async def test_import_search_returns_partial_warning_and_remote_total(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.routers.jobs.import_job_search",
        AsyncMock(
            return_value={
                "offers": [
                    {
                        "source_url": "https://www.olx.pl/oferta/praca/role-CID4-IDone.html",
                        "role": f"Role {index}",
                    }
                    for index in range(52)
                ],
                "total_count": 570,
                "partial": True,
                "warning": (
                    "Partial OLX import: 52 of 570 offers loaded; "
                    "OLX blocked page 2 with HTTP 403."
                ),
                "blocked_page": 2,
                "http_status": 403,
            }
        ),
    )

    async with client:
        response = await client.post(
            "/api/v1/jobs/import-search",
            json={"url": "https://www.olx.pl/praca/poznan/?search%5Bdist%5D=50"},
        )

    assert response.status_code == 200
    body = response.json()
    assert len(body["offers"]) == 52
    assert body["total_count"] == 570
    assert body["partial"] is True
    assert body["blocked_page"] == 2
    assert body["http_status"] == 403
    assert "52 of 570" in body["warning"]


async def test_import_search_marks_offers_already_queued_for_this_account(
    client: AsyncClient,
    isolated_db: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offer_url = "https://www.olx.pl/oferta/praca/it-support.html"
    monkeypatch.setattr(
        "app.routers.jobs.import_job_search",
        AsyncMock(
            return_value={
                "total_count": 1,
                "offers": [{"source_url": offer_url, "role": "IT Support"}],
            }
        ),
    )
    await isolated_db.create_queue_item(
        "previous-offer", "resume-a", "IT support job", source_url=offer_url
    )

    async with client:
        response = await client.post(
            "/api/v1/jobs/import-search", json={"url": "https://www.olx.pl/praca/"}
        )

    assert response.status_code == 200
    offer = response.json()["offers"][0]
    assert offer["already_in_cvka"] is True
    assert offer["cvka_status"] == "pending"


async def test_offer_history_is_scoped_to_the_current_account(
    isolated_db: Database,
) -> None:
    offer_url = "https://www.pracuj.pl/praca/software-engineer,oferta,123"
    owner = set_tenant_id("account-a")
    await isolated_db.create_queue_item(
        "account-a-offer", "resume-a", "Software Engineer", source_url=offer_url
    )
    reset_tenant_id(owner)

    owner = set_tenant_id("account-b")
    history = await isolated_db.get_offer_history([offer_url])
    reset_tenant_id(owner)

    assert history == {}


async def test_offer_history_survives_queue_item_removal(
    isolated_db: Database,
) -> None:
    offer_url = "https://www.pracuj.pl/praca/software-engineer,oferta,123"
    job = await isolated_db.create_job(
        "Previously tailored job description", metadata={"source_url": offer_url}
    )
    item = await isolated_db.create_queue_item(
        "completed-offer", "resume-a", "Software Engineer", source_url=offer_url
    )
    await isolated_db.update_queue_item(item["item_id"], {"job_id": job["job_id"]})
    await isolated_db.delete_queue_item(item["item_id"])

    assert await isolated_db.get_offer_history([offer_url]) == {offer_url: "used"}


async def test_saved_offer_survives_queue_page_reload_and_can_be_deleted(
    client: AsyncClient,
    isolated_db: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import_offer = AsyncMock(
        return_value={
            "source_url": "https://www.pracuj.pl/praca/it-support,oferta,123",
            "job_description": "Pełny opis obsługi użytkowników i wdrożeń IT.",
            "role": "IT Support",
            "company": "Example",
            "job_req_id": "",
        }
    )
    monkeypatch.setattr("app.routers.jobs.import_job_offer", import_offer)
    body = {
        "source_url": "https://www.pracuj.pl/praca/it-support,oferta,123",
        "summary": "Wsparcie użytkowników i wdrażanie oprogramowania.",
    }

    async with client:
        saved = await client.post("/api/v1/jobs/saved-offers", json=body)
        duplicate = await client.post("/api/v1/jobs/saved-offers", json=body)
        listed = await client.get("/api/v1/jobs/saved-offers")
        history = await isolated_db.get_offer_history([body["source_url"]])
        removed = await client.delete(
            f"/api/v1/jobs/saved-offers/{saved.json()['job_id']}"
        )
        empty = await client.get("/api/v1/jobs/saved-offers")

    assert saved.status_code == 200
    assert (
        saved.json()["job_description"]
        == "Pełny opis obsługi użytkowników i wdrożeń IT."
    )
    assert duplicate.json()["job_id"] == saved.json()["job_id"]
    assert len(listed.json()) == 1
    assert history == {body["source_url"]: "saved"}
    assert removed.status_code == 204
    assert empty.json() == []
