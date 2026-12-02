"""Exercise full heavy drafts, selection, and decision tracing without a model."""

import copy
from unittest.mock import AsyncMock

import pytest

from app.services import heavy_rewrite as heavy
from app.services.bullet_scoring import keyword_scores
from app.services.bullet_selector import iter_bullet_rows


@pytest.fixture(autouse=True)
def deterministic_relevance(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep Heavy selection tests independent of the relevance LLM."""

    async def fallback(
        data: dict, job_description: str, keywords: dict
    ) -> tuple[dict, str]:
        del job_description
        return keyword_scores(data, keywords), "keyword_fallback"

    monkeypatch.setattr(heavy, "score_bullets", fallback)


async def test_heavy_keeps_latest_complete_draft_and_repairs_identity(
    sample_resume: dict, monkeypatch
) -> None:
    source = copy.deepcopy(sample_resume)
    source["additional"]["technicalSkills"] = ["Python"]
    good = copy.deepcopy(source)
    good["summary"] = "Builds Python APIs and Docker delivery workflows."
    good["additional"]["technicalSkills"].append("Docker")
    good["workExperience"][0]["description"] = [
        " ".join(source["workExperience"][0]["description"])
    ]
    bad = copy.deepcopy(source)
    bad["summary"] = "Works on software."
    bad["personalInfo"]["email"] = "invented@example.com"
    mock = AsyncMock(side_effect=[good, bad, bad])
    monkeypatch.setattr(heavy, "complete_json", mock)
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    events = []
    monkeypatch.setattr(
        heavy, "trace_heavy_decision", lambda stage, **kw: events.append((stage, kw))
    )
    result = await heavy.rewrite_heavy(
        source,
        "Python Docker Kubernetes",
        {"required_skills": ["Python", "Docker", "Kubernetes"]},
        "en",
    )
    assert result["summary"] == bad["summary"]
    assert result["personalInfo"]["email"] == source["personalInfo"]["email"]
    assert (
        result["workExperience"][0]["description"]
        == source["workExperience"][0]["description"]
    )
    assert mock.await_count == 3
    assert [e["decision"] for _, e in events if "attempt" in e] == ["accepted"] * 3
    assert "Kubernetes" in mock.call_args_list[1].kwargs["prompt"]
    assert len(source["workExperience"][0]["description"]) > 1


async def test_revision_failure_retains_successful_draft(
    sample_resume: dict, monkeypatch
) -> None:
    draft = copy.deepcopy(sample_resume)
    draft["summary"] = "Builds Python APIs and reliable workflows."
    draft["workExperience"][0]["description"][0] = (
        "Built Python APIs and documented Kubernetes deployment workflows"
    )
    mock = AsyncMock(
        side_effect=[draft, RuntimeError("failure"), RuntimeError("failure")]
    )
    monkeypatch.setattr(heavy, "complete_json", mock)
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    warnings = []
    result = await heavy.rewrite_heavy(
        sample_resume,
        "Python Kubernetes",
        {"required_skills": ["Python", "Kubernetes"]},
        "en",
        warnings=warnings,
    )
    assert result["summary"] == draft["summary"]
    assert (
        result["workExperience"][0]["description"][0]
        == draft["workExperience"][0]["description"][0]
    )
    assert warnings


async def test_heavy_keeps_latest_valid_radical_draft_despite_lower_scores_and_writing_findings(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = copy.deepcopy(sample_resume)
    first["summary"] = "Python Docker Kubernetes engineer."
    first["additional"]["technicalSkills"] = ["Python", "Docker", "Kubernetes"]
    first["workExperience"][0]["description"][0] = (
        "Built Python Docker Kubernetes release workflows"
    )
    radical = copy.deepcopy(sample_resume)
    radical["summary"] = "Led end-to-end software delivery for complex teams."
    radical["workExperience"][0]["description"][0] = (
        "Owned production release coordination across engineering and operations."
    )
    radical["personalProjects"][0]["description"][0] = (
        "Designed a complete user onboarding workflow with 99% completion."
    )
    mock = AsyncMock(side_effect=[first, radical, radical])
    monkeypatch.setattr(heavy, "complete_json", mock)
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)

    result = await heavy.rewrite_heavy(
        sample_resume,
        "Python Docker Kubernetes",
        {"required_skills": ["Python", "Docker", "Kubernetes"]},
        "en",
    )

    assert result["summary"] == radical["summary"]
    assert (
        result["workExperience"][0]["description"]
        == radical["workExperience"][0]["description"]
    )
    assert (
        result["personalProjects"][0]["description"]
        == radical["personalProjects"][0]["description"]
    )
    assert mock.await_count == 3


async def test_heavy_tracks_work_keyword_coverage_without_rejecting_drafts(
    sample_resume: dict, monkeypatch
) -> None:
    skills_only = copy.deepcopy(sample_resume)
    skills_only["summary"] = "Python, Docker and Kubernetes engineer."
    skills_only["additional"]["technicalSkills"].append("Kubernetes")
    work_docker = copy.deepcopy(skills_only)
    work_docker["workExperience"][0]["description"][0] = (
        "Built Python APIs and maintained Docker deployment workflows"
    )
    work_kubernetes = copy.deepcopy(work_docker)
    work_kubernetes["personalProjects"][0]["description"][0] = (
        "Built OpenAPI clients and documented Kubernetes deployment workflows"
    )
    mock = AsyncMock(side_effect=[skills_only, work_docker, work_kubernetes])
    monkeypatch.setattr(heavy, "complete_json", mock)
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    events = []
    monkeypatch.setattr(
        heavy, "trace_heavy_decision", lambda stage, **kw: events.append((stage, kw))
    )

    keywords = {"required_skills": ["Python", "Docker", "Kubernetes"]}
    result = await heavy.rewrite_heavy(
        sample_resume, "Python Docker Kubernetes", keywords, "en"
    )

    assert mock.await_count == 3
    assert (
        "PREVIOUS DRAFT\nNone (first draft" in mock.call_args_list[0].kwargs["prompt"]
    )
    assert events[1][1]["decision"] == "accepted"
    assert events[2][1]["decision"] == "accepted"
    assert events[3][1]["decision"] == "accepted"
    assert (
        events[3][1]["candidate"]["overall_score"]
        == events[2][1]["candidate"]["overall_score"]
    )
    assert (
        result["personalProjects"][0]["description"][0]
        == work_kubernetes["personalProjects"][0]["description"][0]
    )
    assessment = heavy.assess_heavy(result, keywords)
    assert assessment["missing_keywords"] == []
    assert assessment["missing_in_experience_and_projects"] == []
    assert assessment["experience_keyword_coverage"] == 100.0


def test_heavy_preserves_rewritten_bullets_and_repairs_only_identity(
    sample_resume: dict,
) -> None:
    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["company"] = "Invented employer"
    candidate["workExperience"][0]["title"] = "Invented title"
    candidate["workExperience"][0]["description"][0] = (
        "Documented Python API troubleshooting and supported Docker releases"
    )
    candidate["personalProjects"][0]["name"] = "Invented project"
    candidate["personalProjects"][0]["description"][0] = (
        "Built OpenAPI clients and documented Kubernetes workflows"
    )
    result = heavy.preserve_heavy(sample_resume, candidate)
    assert (
        result["workExperience"][0]["company"]
        == sample_resume["workExperience"][0]["company"]
    )
    assert (
        result["workExperience"][0]["title"]
        == sample_resume["workExperience"][0]["title"]
    )
    assert (
        result["personalProjects"][0]["name"]
        == sample_resume["personalProjects"][0]["name"]
    )
    assert (
        result["workExperience"][0]["description"][0]
        == candidate["workExperience"][0]["description"][0]
    )
    assert (
        result["personalProjects"][0]["description"][0]
        == candidate["personalProjects"][0]["description"][0]
    )

    candidate["workExperience"][0]["description"][0] += " with 99% success"
    repaired = heavy.preserve_heavy(sample_resume, candidate)
    assert (
        repaired["workExperience"][0]["description"]
        == candidate["workExperience"][0]["description"]
    )


async def test_heavy_prefers_keyword_evidence_spread_across_bullets(
    sample_resume: dict, monkeypatch
) -> None:
    concentrated = copy.deepcopy(sample_resume)
    concentrated["workExperience"][0]["description"][0] = (
        "Built REST APIs serving 50K requests/day using Python, FastAPI and Docker"
    )
    distributed = copy.deepcopy(concentrated)
    distributed["workExperience"][0]["description"][1] = (
        "Led Docker migration from monolith to microservices architecture"
    )
    distributed["personalProjects"][0]["description"][0] = (
        "Built a Docker-packaged CLI tool generating API clients from OpenAPI specs"
    )
    mock = AsyncMock(side_effect=[concentrated, distributed, distributed])
    monkeypatch.setattr(heavy, "complete_json", mock)
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    events = []
    monkeypatch.setattr(
        heavy, "trace_heavy_decision", lambda stage, **kw: events.append((stage, kw))
    )

    keywords = {"required_skills": ["Python", "Docker", "Kubernetes"]}
    result = await heavy.rewrite_heavy(
        sample_resume, "Python Docker Kubernetes", keywords, "en"
    )

    assert (
        result["workExperience"][0]["description"][1]
        == distributed["workExperience"][0]["description"][1]
    )
    assert (
        result["personalProjects"][0]["description"][0]
        == distributed["personalProjects"][0]["description"][0]
    )
    assert (
        events[2][1]["candidate"]["overall_score"]
        == events[2][1]["previous"]["overall_score"]
    )
    assert (
        events[2][1]["candidate"]["experience_keyword_coverage"]
        == events[2][1]["previous"]["experience_keyword_coverage"]
    )
    assert (
        events[2][1]["candidate"]["matched_bullet_count"]
        > events[2][1]["previous"]["matched_bullet_count"]
    )
    assert events[2][1]["decision"] == "accepted"


def test_heavy_bullet_coverage_ignores_plain_project_rows(
    sample_resume: dict,
) -> None:
    data = copy.deepcopy(sample_resume)
    data["workExperience"][0]["description"][0] += " with Kubernetes"
    data["personalProjects"][0]["descriptionStyles"] = ["plain", "bullet"]
    data["personalProjects"][0]["description"][0] = "Kubernetes project subtitle"

    assessment = heavy.assess_heavy(data, {"required_skills": ["Kubernetes"]})

    assert assessment["matched_bullet_count"] == 1
    assert assessment["total_bullet_count"] == 6
    assert round(assessment["experience_bullet_coverage"], 2) == 16.67
    assert (
        "personalProjects[0].description[0]" not in assessment["unmatched_bullet_paths"]
    )


def test_heavy_revision_feedback_identifies_source_repeats_and_overloaded_bullets(
    sample_resume: dict,
) -> None:
    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["description"][1] = " ".join(
        ["Configured systems and documented incidents"] * 10
    )

    feedback = heavy.heavy_bullet_revision_diagnostics(sample_resume, candidate)

    assert "workExperience[0].description[0]" in feedback["unchanged_bullet_paths"]
    assert "workExperience[0].description[1]" not in feedback["unchanged_bullet_paths"]
    assert feedback["overlong_bullet_paths"] == ["workExperience[0].description[1]"]


def test_heavy_prompt_template_keeps_identity_and_removes_narrative_anchors(
    sample_resume: dict,
) -> None:
    source = copy.deepcopy(sample_resume)
    template = heavy.heavy_identity_template(source)

    assert template["personalInfo"] == source["personalInfo"]
    assert template["workExperience"][0]["id"] == source["workExperience"][0]["id"]
    assert (
        template["personalProjects"][0]["name"] == source["personalProjects"][0]["name"]
    )
    assert template["summary"] == ""
    assert template["workExperience"][0]["description"] == []
    assert template["personalProjects"][0]["description"] == []
    assert template["additional"]["technicalSkills"] == []
    assert source == sample_resume


async def test_heavy_prefers_semantic_bullet_evidence_when_ats_is_tied(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = copy.deepcopy(sample_resume)
    first["workExperience"][0]["description"][0] += " and Docker"
    second = copy.deepcopy(first)
    second["personalProjects"][0]["description"][0] = (
        "Guided users through setup of generated OpenAPI clients"
    )

    async def judge(
        data: dict, job_description: str, keywords: dict
    ) -> tuple[dict, str]:
        del job_description, keywords
        scores = {key: 20.0 for key, _, _ in iter_bullet_rows(data)}
        if "Docker" in data["workExperience"][0]["description"][0]:
            scores[("workExperience", 0, 0)] = 70.0
        if "Guided users" in data["personalProjects"][0]["description"][0]:
            scores[("personalProjects", 0, 0)] = 80.0
        return scores, "llm"

    monkeypatch.setattr(heavy, "score_bullets", judge)
    monkeypatch.setattr(
        heavy, "complete_json", AsyncMock(side_effect=[first, second, second])
    )
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)

    result = await heavy.rewrite_heavy(
        sample_resume,
        "Python Docker customer onboarding",
        {"required_skills": ["Python", "Docker"]},
        "en",
    )

    assert (
        result["personalProjects"][0]["description"][0]
        == second["personalProjects"][0]["description"][0]
    )


async def test_all_invalid_drafts_fail_instead_of_reporting_unchanged_cv_as_success(
    sample_resume: dict, monkeypatch
) -> None:
    import pytest

    monkeypatch.setattr(heavy, "complete_json", AsyncMock(return_value={}))
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    with pytest.raises(ValueError, match="No valid heavy rewrite"):
        await heavy.rewrite_heavy(
            sample_resume, "Python", {"required_skills": ["Python"]}, "en"
        )


def test_pipeline_decision_is_written_to_private_jsonl(monkeypatch, tmp_path) -> None:
    import json
    import os

    from app.config import settings
    from app.services.progress import tracked_progress

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "capture_heavy_prompt_traces", True)
    with tracked_progress("heavy-decision-test", "heavy_optimize", timed=True):
        heavy.trace_heavy_decision(
            "heavy_optimize",
            decision="rejected",
            reason="score_regression",
            previous={"overall_score": 80},
            candidate={"overall_score": 70},
        )
    path = (
        settings.sqlite_path.parent
        / "heavy_prompt_traces"
        / "heavy-decision-test.jsonl"
    )
    event = json.loads(path.read_text())
    assert event["event"] == "heavy_decision"
    assert event["reason"] == "score_regression"
    assert event["candidate"]["overall_score"] == 70
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
