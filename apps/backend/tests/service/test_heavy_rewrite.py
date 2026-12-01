"""Exercise full heavy drafts, selection, and decision tracing without a model."""

import copy
from unittest.mock import AsyncMock

from app.services import heavy_rewrite as heavy


async def test_heavy_keeps_best_complete_draft_and_reports_repairs(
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
    assert result["summary"] == good["summary"]
    assert result["personalInfo"]["email"] == source["personalInfo"]["email"]
    assert len(result["workExperience"][0]["description"]) == 1
    assert mock.await_count == 3
    assert any(e.get("decision") == "rejected" for _, e in events)
    assert "Kubernetes" in mock.call_args_list[1].kwargs["prompt"]
    assert len(source["workExperience"][0]["description"]) > 1


async def test_revision_failure_retains_successful_draft(
    sample_resume: dict, monkeypatch
) -> None:
    draft = copy.deepcopy(sample_resume)
    draft["summary"] = "Builds Python APIs and reliable workflows."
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
    assert warnings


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
