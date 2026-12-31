"""The writing loop inside tailoring, the progress stream and Heavy rewrite.

Real routers and a real temp database; every LLM boundary is mocked.
"""

import asyncio
import copy
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.routers import resumes as resumes_router
from app.schemas.models import ResumeChange
from app.services import queue_worker
from app.services.improver import apply_diffs
from app.services.progress import progress_events, tracked_progress

WEAK = "Responsible for the migration from monolith to microservices"
REWRITE = "Moved the monolith to microservices, ending shared-release deploys"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _master_and_job(sample_resume: dict[str, Any]) -> tuple[str, str]:
    data = copy.deepcopy(sample_resume)
    data["workExperience"][0]["description"][1] = WEAK
    with (
        patch(
            "app.routers.resumes.parse_document",
            new_callable=AsyncMock,
            return_value="# Jane Doe\n",
        ),
        patch(
            "app.routers.resumes.parse_resume_to_json",
            new_callable=AsyncMock,
            return_value=data,
        ),
    ):
        async with _client() as client:
            upload = await client.post(
                "/api/v1/resumes/upload",
                files={"file": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
            )
    assert upload.status_code == 200, upload.text
    async with _client() as client:
        job = await client.post(
            "/api/v1/jobs/upload",
            json={
                "job_descriptions": [
                    "Senior backend engineer. Python, FastAPI, microservices, AWS. "
                    "Lead platform migrations and mentor engineers."
                ]
            },
        )
    assert job.status_code == 200, job.text
    return upload.json()["resume_id"], job.json()["job_id"][0]


def _tailor_mocks() -> list[Any]:
    return [
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value={"keywords": ["microservices"], "required_skills": ["Python"]},
        ),
        patch(
            "app.routers.resumes.generate_skill_target_plan",
            new_callable=AsyncMock,
            return_value={"accepted": [], "rejected": []},
        ),
        patch(
            "app.routers.resumes.generate_resume_diffs",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(changes=[]),
        ),
        patch(
            "app.routers.resumes.refine_resume",
            new_callable=AsyncMock,
            side_effect=RuntimeError("refinement disabled for test"),
        ),
        patch(
            "app.routers.resumes.generate_resume_title",
            new_callable=AsyncMock,
            return_value="Backend Engineer - Acme",
        ),
    ]


async def _preview(
    resume_id: str, job_id: str, llm: AsyncMock, prompt_id: str = "keywords"
) -> dict[str, Any]:
    mocks = _tailor_mocks()
    for mock in mocks:
        mock.start()
    try:
        with patch("app.services.writing_loop.complete_json", llm):
            async with _client() as client:
                resp = await client.post(
                    "/api/v1/resumes/improve/preview",
                    json={
                        "resume_id": resume_id,
                        "job_id": job_id,
                        "prompt_id": prompt_id,
                    },
                )
    finally:
        for mock in mocks:
            mock.stop()
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_writing_check_returns_duplicate_openers_from_the_public_api() -> None:
    async with _client() as client:
        response = await client.post(
            "/api/v1/writing/check",
            json={
                "resume_data": {
                    "workExperience": [
                        {
                            "title": "Engineer",
                            "company": "Acme",
                            "description": [
                                "Built the billing API",
                                "Built the search page",
                            ],
                            "descriptionStyles": ["bullet", "bullet"],
                        }
                    ]
                }
            },
        )

    assert response.status_code == 200, response.text
    assert any(
        finding["rule"] == "duplicate_opener"
        and finding["path"] == "workExperience[0].description[1]"
        for finding in response.json()["findings"]
    )


async def test_writing_improve_returns_ai_macro_flags_after_finalization() -> None:
    llm = AsyncMock(
        side_effect=[
            {
                "bullets": [
                    {
                        "path": "summary",
                        "unsupported_summary_claim": True,
                        "note": "The roles below do not support this claim.",
                    },
                    {
                        "path": "workExperience[0].description[0]",
                        "unclear_ownership": True,
                        "split_recommended": True,
                        "contextual_fluff": True,
                        "note": "Clarify your contribution and name the quality practices.",
                    },
                ]
            },
            {"changes": []},
        ]
    )
    with patch("app.services.writing_loop.complete_json", llm):
        async with _client() as client:
            response = await client.post(
                "/api/v1/writing/improve",
                json={
                    "resume_data": {
                        "summary": "Senior React engineer and team leader.",
                        "workExperience": [
                            {
                                "title": "Engineer",
                                "company": "Acme",
                                "years": "2022 - 2025",
                                "description": [
                                    "We handled quality work across the product."
                                ],
                            }
                        ],
                    }
                },
            )

    assert response.status_code == 200, response.text
    findings = {
        (finding["path"], finding["rule"])
        for finding in response.json()["writing"]["findings"]
    }
    assert ("summary", "unsupported_summary_claim") in findings
    assert ("workExperience[0].description[0]", "unclear_ownership") in findings
    assert ("workExperience[0].description[0]", "split_recommended") in findings
    assert ("workExperience[0].description[0]", "contextual_fluff") in findings


async def test_writing_improve_splits_flagged_bullet_and_reports_full_change() -> None:
    original = (
        "Built the booking system and trained staff on it, then managed customer calls"
    )
    first = "Built the booking system and trained staff on it"
    second = "Managed customer calls"
    llm = AsyncMock(
        side_effect=[
            {
                "bullets": [
                    {
                        "path": "workExperience[0].description[0]",
                        "split_recommended": True,
                        "note": "Separate system work from customer calls.",
                    }
                ]
            },
            {
                "changes": [
                    {
                        "path": "workExperience[0].description[0]",
                        "action": "split",
                        "original": original,
                        "value": [first, second],
                        "reason": "Separate unrelated responsibilities.",
                    }
                ]
            },
        ]
    )
    with patch("app.services.writing_loop.complete_json", llm):
        async with _client() as client:
            response = await client.post(
                "/api/v1/writing/improve",
                json={
                    "resume_data": {
                        "workExperience": [
                            {
                                "title": "Coordinator",
                                "description": [original, "Handled weekly reports"],
                                "descriptionStyles": ["plain", "bullet"],
                            }
                        ]
                    }
                },
            )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["improved_data"]["workExperience"][0]["description"] == [
        first,
        second,
        "Handled weekly reports",
    ], result["improved_data"]["workExperience"][0]
    assert result["improved_data"]["workExperience"][0]["descriptionStyles"] == [
        "plain",
        "plain",
        "bullet",
    ]
    assert result["changes"] == [
        {
            "path": "workExperience[0].description[0]",
            "before": original,
            "after": f"{first}\n{second}",
        }
    ]


async def test_preview_rewrites_weak_bullet_and_confirm_accepts_it(
    isolated_db: Any, sample_resume: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(resumes_router, "get_content_language", lambda: "en")
    resume_id, job_id = await _master_and_job(sample_resume)
    llm = AsyncMock(
        side_effect=[
            {"bullets": []},
            {
                "changes": [
                    {
                        "path": "workExperience[0].description[1]",
                        "action": "replace",
                        "original": WEAK,
                        "value": REWRITE,
                        "reason": "weak opener",
                    }
                ]
            },
        ]
    )
    data = await _preview(resume_id, job_id, llm)

    assert data["resume_preview"]["workExperience"][0]["description"][1] == REWRITE
    writing = data["writing"]
    assert writing["rewritten_paths"] == ["workExperience[0].description[1]"]
    assert writing["score"] > writing["before_score"]
    assert not any(f["rule"] == "weak_opener" for f in writing["findings"])

    with patch(
        "app.routers.resumes.generate_resume_title",
        new_callable=AsyncMock,
        return_value="Backend Engineer - Acme",
    ):
        async with _client() as client:
            confirm = await client.post(
                "/api/v1/resumes/improve/confirm",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "preview_id": data["preview_id"],
                    "improved_data": data["resume_preview"],
                    "improvements": data["improvements"],
                },
            )
    assert confirm.status_code == 200, confirm.text
    saved = await isolated_db.get_resume(confirm.json()["data"]["resume_id"])
    assert saved["processed_data"]["workExperience"][0]["description"][1] == REWRITE


async def test_light_nudge_critiques_without_rewriting(
    isolated_db: Any, sample_resume: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(resumes_router, "get_content_language", lambda: "en")
    resume_id, job_id = await _master_and_job(sample_resume)
    llm = AsyncMock(
        return_value={
            "bullets": [
                {
                    "path": "workExperience[0].description[1]",
                    "no_outcome": True,
                    "weak_opener": True,
                    "note": "Say what the migration changed.",
                }
            ]
        }
    )
    data = await _preview(resume_id, job_id, llm, prompt_id="nudge")

    assert llm.await_count == 1
    assert data["resume_preview"]["workExperience"][0]["description"][1] == WEAK
    assert data["writing"]["rewritten_paths"] == []
    assert [n["note"] for n in data["writing"]["critic_notes"]] == [
        "Say what the migration changed."
    ]


async def test_heavy_preview_uses_grounded_writer_and_preserves_rewritten_bullets(
    isolated_db: Any,
    sample_resume: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import heavy_rewrite

    monkeypatch.setattr(resumes_router, "get_content_language", lambda: "en")
    resume_id, job_id = await _master_and_job(sample_resume)
    source = (await isolated_db.get_resume(resume_id))["processed_data"]
    draft = copy.deepcopy(source)
    draft["personalInfo"]["title"] = "Product Engineer"
    draft["summary"] = "Builds Python APIs and improves backend workflows."
    draft["workExperience"][0]["description"][0] = (
        "Delivered: " + source["workExperience"][0]["description"][0]
    )
    model = AsyncMock(return_value=draft)
    monkeypatch.setattr(heavy_rewrite, "complete_json", model)
    monkeypatch.setattr(
        heavy_rewrite,
        "analyze_heavy_offer",
        AsyncMock(
            return_value={
                "target_language": "en",
                "clean_role_title": "Product Engineer",
                "verifiable_requirements": [],
                "conceptual_and_transferable": [],
                "semantic_bridges": [],
                "professional_skill_terms": [],
                "confirmed_answer_ids": [],
            }
        ),
    )
    monkeypatch.setattr(
        heavy_rewrite, "audit_heavy", AsyncMock(return_value=(draft, []))
    )
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            AsyncMock(
                return_value={"role": "Product Engineer", "required_skills": ["Python"]}
            ),
        ),
        patch("app.routers.resumes.generate_resume_diffs", AsyncMock()) as diffs,
        patch("app.routers.resumes.generate_skill_target_plan", AsyncMock()) as planner,
        patch(
            "app.routers.resumes._generate_auxiliary_messages",
            AsyncMock(return_value=(None, None, None, None, [])),
        ),
    ):
        async with _client() as client:
            prepare = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert prepare.status_code == 200, prepare.text
            response = await client.post(
                "/api/v1/resumes/improve/preview",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "prompt_id": "heavy",
                    "heavy_source_fingerprint": prepare.json()["fingerprint"],
                    "heavy_answers": [
                        {
                            "id": question["id"],
                            "keyword": question["keyword"],
                            "level": "none",
                            "context": "",
                            "answer": "I do not have this experience.",
                        }
                        for question in prepare.json()["questions"]
                    ],
                },
            )
            assert response.status_code == 200, response.text
            data = response.json()["data"]
            result = data["resume_preview"]
            assert result["summary"] == draft["summary"]
            assert "Python" in result["additional"]["technicalSkills"]
            assert result["workExperience"][0]["description"][0].startswith(
                "Delivered: "
            )
            assert result["personalInfo"]["title"] == "Product Engineer"
            confirm = await client.post(
                "/api/v1/resumes/improve/confirm",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "preview_id": data["preview_id"],
                    "improved_data": result,
                    "improvements": data["improvements"],
                },
            )
            assert confirm.status_code == 200, confirm.text
    stored = await isolated_db.get_resume(confirm.json()["data"]["resume_id"])
    assert (
        stored["processed_data"]["workExperience"][0]["description"]
        == result["workExperience"][0]["description"]
    )
    model.assert_awaited_once()
    diffs.assert_not_awaited()
    planner.assert_not_awaited()


async def test_heavy_queue_completes_every_required_rewrite(
    isolated_db: Any,
    sample_resume: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import heavy_rewrite

    monkeypatch.setattr(resumes_router, "get_content_language", lambda: "en")
    source = copy.deepcopy(sample_resume)
    source["workExperience"][0]["description"][0] = (
        "Investigated Linux server alerts and documented security issues"
    )
    resume = await isolated_db.create_resume(
        content=json.dumps(source),
        content_type="json",
        processed_data=source,
        is_master=True,
        processing_status="ready",
    )
    await isolated_db.create_queue_item(
        "heavy-queue-item",
        resume["resume_id"],
        "Security operations",
        rate_limit_seconds=0,
        prompt_id="heavy",
        heavy_answers=[
            {
                "id": "q1",
                "keyword": "Elastic SIEM",
                "level": "none",
                "context": "",
                "answer": "I do not have this experience.",
            }
        ],
    )
    draft = copy.deepcopy(source)
    draft["summary"] = "Builds Python services and monitors infrastructure."
    draft["workExperience"][0]["description"][0] = (
        "Documented security issues while investigating Linux server alerts"
    )
    monkeypatch.setattr(heavy_rewrite, "complete_json", AsyncMock(return_value=draft))
    monkeypatch.setattr(
        heavy_rewrite,
        "analyze_heavy_offer",
        AsyncMock(
            return_value={
                "target_language": "en",
                "clean_role_title": "Security operations",
                "verifiable_requirements": ["Elastic SIEM"],
                "conceptual_and_transferable": [],
                "semantic_bridges": [],
                "professional_skill_terms": [],
                "confirmed_answer_ids": [],
            }
        ),
    )
    monkeypatch.setattr(
        heavy_rewrite, "audit_heavy", AsyncMock(return_value=(draft, []))
    )
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            AsyncMock(return_value={"required_skills": ["Elastic SIEM"]}),
        ),
        patch("app.routers.resumes.generate_resume_diffs", AsyncMock()) as diffs,
        patch(
            "app.routers.resumes._generate_auxiliary_messages",
            AsyncMock(return_value=(None, None, None, None, [])),
        ),
        patch(
            "app.routers.resumes.generate_resume_title",
            AsyncMock(return_value="Security operations"),
        ),
    ):
        await queue_worker.QueueManager().drain()
    item = await isolated_db.get_queue_item("heavy-queue-item")
    assert item is not None and item["status"] == "completed"
    result = await isolated_db.get_resume(item["tailored_resume_id"])
    assert result["processed_data"]["summary"] == draft["summary"]
    assert (
        "Elastic SIEM" not in result["processed_data"]["additional"]["technicalSkills"]
    )
    assert (
        result["processed_data"]["workExperience"][0]["description"][0]
        == draft["workExperience"][0]["description"][0]
    )
    diffs.assert_not_awaited()


async def test_ronaldinho_is_the_only_offered_prompt_option(isolated_db: Any) -> None:
    async with _client() as client:
        resp = await client.get("/api/v1/config/prompts")
    assert resp.status_code == 200
    assert [option["id"] for option in resp.json()["prompt_options"]] == ["ronaldinho"]


def test_bullet_reorder_runs_after_rewrites_and_only_when_allowed(
    sample_resume: dict[str, Any],
) -> None:
    rows = sample_resume["workExperience"][0]["description"]
    changes = [
        ResumeChange(
            path="workExperience[0].description",
            action="reorder",
            original=None,
            value=[rows[2], rows[0], rows[1]],
            reason="strongest first",
        ),
        ResumeChange(
            path="workExperience[0].description[0]",
            action="replace",
            original=rows[0],
            value="Built FastAPI REST APIs in Python serving 50K requests/day",
            reason="CAR",
        ),
    ]
    result, applied, rejected = apply_diffs(
        sample_resume, changes, allow_bullet_reorder=True
    )
    assert result["workExperience"][0]["description"] == [
        rows[2],
        "Built FastAPI REST APIs in Python serving 50K requests/day",
        rows[1],
    ]
    assert len(applied) == 2 and rejected == []

    _, _, rejected = apply_diffs(sample_resume, changes[:1])
    assert len(rejected) == 1

    not_a_permutation = changes[0].model_copy(update={"value": [rows[0], rows[1]]})
    _, _, rejected = apply_diffs(
        sample_resume, [not_a_permutation], allow_bullet_reorder=True
    )
    assert len(rejected) == 1


async def test_progress_events_stream_stages_then_done() -> None:
    events: list[str] = []

    async def consume() -> None:
        async for event in progress_events("p1", max_seconds=5):
            events.append(event)

    with tracked_progress("p1", "load_job_keywords") as progress:
        task = asyncio.create_task(consume())
        await asyncio.sleep(0.3)
        progress["stage"] = "critique_writing"
        await asyncio.sleep(0.3)
    await asyncio.wait_for(task, timeout=3)

    stages = [
        json.loads(e.split("data: ", 1)[1])["stage"]
        for e in events
        if e.startswith("data: ")
    ]
    assert stages[0] == "load_job_keywords"
    assert stages[1:] == ["critique_writing", "critique_writing"]
    final_payload = json.loads(events[-2].split("data: ", 1)[1])
    assert final_payload["elapsed_ms"] == 0
    assert [item["stage"] for item in final_payload["completed_stages"]] == [
        "load_job_keywords",
        "critique_writing",
    ]
    assert all(item["duration_ms"] >= 200 for item in final_payload["completed_stages"])
    assert events[-1].startswith("event: done")


async def test_progress_endpoint_serves_event_stream(isolated_db: Any) -> None:
    with tracked_progress("p2", "refine_resume"):
        pass
    async with _client() as client:
        resp = await client.get("/api/v1/resumes/improve/progress/p2")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in resp.headers["cache-control"]
    assert '"stage": "refine_resume"' in resp.text
    assert "event: done" in resp.text


@pytest.mark.parametrize("bad", ["../etc", "x" * 65, "a b"])
async def test_preview_rejects_malformed_progress_ids(
    isolated_db: Any, bad: str
) -> None:
    async with _client() as client:
        resp = await client.post(
            "/api/v1/resumes/improve/preview",
            json={"resume_id": "r", "job_id": "j", "progress_id": bad},
        )
    assert resp.status_code == 422
