"""Exercise the fact-constrained Heavy writer and its independent audit."""

import copy
from unittest.mock import AsyncMock

import pytest

from app.services import heavy_rewrite as heavy


@pytest.fixture(autouse=True)
def model_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(heavy, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy, "get_model_name", lambda config: "test")
    monkeypatch.setattr(heavy, "get_safe_max_tokens", lambda *args, **kwargs: 8192)
    monkeypatch.setattr(
        heavy,
        "analyze_heavy_offer",
        AsyncMock(
            return_value={
                "target_language": "en",
                "clean_role_title": "Target role",
                "verifiable_requirements": [],
                "conceptual_and_transferable": [],
                "semantic_bridges": [],
                "clarifying_questions": [],
                "confirmed_answer_ids": ["skill_0"],
            }
        ),
    )


async def test_heavy_generates_once_then_runs_independent_audit(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = copy.deepcopy(sample_resume)
    writer = AsyncMock(return_value=draft)
    critic = AsyncMock(return_value=(draft, []))
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(heavy, "audit_heavy", critic)
    result = await heavy.rewrite_heavy(
        sample_resume, "Python role", {"required_skills": ["Python"]}, "en"
    )
    assert result == draft
    assert [call.kwargs["operation_name"] for call in writer.await_args_list] == [
        "heavy_grounded_rewrite",
    ]
    critic.assert_awaited_once()


async def test_heavy_keeps_rewritten_bullets_without_expansion(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = copy.deepcopy(sample_resume)
    rewritten = copy.deepcopy(source)
    for section in ("workExperience", "personalProjects"):
        for entry in rewritten[section]:
            entry["description"] = [
                f"Delivered: {bullet}" for bullet in entry["description"]
            ]
    bridge = {
        "offer_phrase": "team coordination",
        "verified_cv_evidence": source["workExperience"][0]["description"][0],
    }
    planner = AsyncMock(
        return_value={
            "target_language": "en",
            "clean_role_title": "Project Manager",
            "verifiable_requirements": [],
            "conceptual_and_transferable": ["team coordination"],
            "semantic_bridges": [bridge],
            "clarifying_questions": [],
            "confirmed_answer_ids": [],
        }
    )
    writer = AsyncMock(return_value=rewritten)
    monkeypatch.setattr(heavy, "analyze_heavy_offer", planner)
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(heavy, "audit_heavy", AsyncMock(return_value=(rewritten, [])))
    await heavy.rewrite_heavy(source, "Project Manager", {}, "en")
    assert [call.kwargs["operation_name"] for call in writer.await_args_list] == [
        "heavy_grounded_rewrite",
    ]


async def test_heavy_uses_critic_correction_without_expansion(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = copy.deepcopy(sample_resume)
    rewritten = copy.deepcopy(source)
    for section in ("workExperience", "personalProjects"):
        for entry in rewritten[section]:
            entry["description"] = [
                f"Delivered: {bullet}" for bullet in entry["description"]
            ]
    writer = AsyncMock(return_value=rewritten)
    critic = AsyncMock(return_value=(source, ["reverted"]))
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(heavy, "audit_heavy", critic)
    result = await heavy.rewrite_heavy(source, "Python role", {}, "en")
    assert result == source
    assert critic.await_count == 1
    assert [call.kwargs["operation_name"] for call in writer.await_args_list] == [
        "heavy_grounded_rewrite",
    ]


async def test_heavy_plans_the_same_terms_that_ats_scores(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    planner = AsyncMock(
        return_value={
            "target_language": "en",
            "clean_role_title": "Project Manager",
            "verifiable_requirements": [],
            "conceptual_and_transferable": ["Team coordination"],
            "semantic_bridges": [],
            "clarifying_questions": [],
            "confirmed_answer_ids": [],
        }
    )
    monkeypatch.setattr(heavy, "analyze_heavy_offer", planner)
    monkeypatch.setattr(heavy, "complete_json", AsyncMock(return_value=sample_resume))
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(return_value=(sample_resume, []))
    )
    keywords = {
        "role": "Project Manager",
        "keywords": ["Team coordination"],
        "required_skills": ["Jira"],
    }
    await heavy.rewrite_heavy(sample_resume, "Project Manager", keywords, "en")
    assert planner.await_args.kwargs["scored_terms"] == ["Jira", "Team coordination"]
    assert keywords["clean_role_title"] == "Project Manager"


async def test_supported_short_ats_skills_are_reviewed_by_the_critic(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = copy.deepcopy(sample_resume)
    bridge = {
        "offer_phrase": "Team coordination",
        "verified_cv_evidence": source["workExperience"][0]["description"][0],
    }
    planner = AsyncMock(
        return_value={
            "target_language": "en",
            "clean_role_title": "Project Manager",
            "verifiable_requirements": [],
            "conceptual_and_transferable": ["Team coordination"],
            "semantic_bridges": [bridge],
            "clarifying_questions": [],
            "confirmed_answer_ids": [],
        }
    )
    critic = AsyncMock(return_value=(source, []))
    monkeypatch.setattr(heavy, "analyze_heavy_offer", planner)
    monkeypatch.setattr(heavy, "complete_json", AsyncMock(return_value=source))
    monkeypatch.setattr(heavy, "audit_heavy", critic)
    await heavy.rewrite_heavy(source, "Project Manager", {}, "en")
    assert (
        "Team coordination"
        in critic.await_args.args[1]["additional"]["technicalSkills"]
    )
    assert "Team coordination" not in source["additional"]["technicalSkills"]


async def test_writer_gets_original_tasks_and_skills(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = AsyncMock(return_value=sample_resume)
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(return_value=(sample_resume, []))
    )
    await heavy.rewrite_heavy(sample_resume, "Kubernetes", {}, "en")
    prompt = writer.await_args_list[0].kwargs["prompt"]
    assert sample_resume["workExperience"][0]["description"][0] in prompt
    assert "Kubernetes" in prompt
    assert "the complete, verified truth about the candidate" in prompt
    assert "source_sections" in prompt
    assert "SOURCE_CV" not in prompt


async def test_user_answers_are_visible_to_writer_and_critic(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = AsyncMock(return_value=sample_resume)
    critic = AsyncMock(return_value=(sample_resume, []))
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(heavy, "audit_heavy", critic)
    answers = [
        {
            "id": "skill_0",
            "keyword": "Jira",
            "answer": "Used Jira in a university project",
        }
    ]
    await heavy.rewrite_heavy(sample_resume, "Jira", {}, "en", answers=answers)
    assert "university project" in writer.await_args.kwargs["prompt"]
    assert critic.await_args.args[2][0]["answer"] == answers[0]["answer"]


async def test_skipped_answers_add_no_facts(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = AsyncMock(return_value=sample_resume)
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(return_value=(sample_resume, []))
    )
    await heavy.rewrite_heavy(sample_resume, "SAP", {}, "en", answers=[])
    assert '"confirmed_answers": []' in writer.await_args.kwargs["prompt"]


async def test_legacy_strength_value_does_not_change_heavy_prompt(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = AsyncMock(return_value=sample_resume)
    monkeypatch.setattr(heavy, "complete_json", writer)
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(return_value=(sample_resume, []))
    )
    await heavy.rewrite_heavy(sample_resume, "Python", {}, "en", strength="safe")
    await heavy.rewrite_heavy(sample_resume, "Python", {}, "en", strength="strong")
    prompts = [call.kwargs["prompt"] for call in writer.await_args_list]
    assert prompts[0] == prompts[1]
    assert "target vocabulary, not evidence" in prompts[0]


async def test_writer_failure_fails_closed(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        heavy, "complete_json", AsyncMock(side_effect=RuntimeError("writer down"))
    )
    critic = AsyncMock()
    monkeypatch.setattr(heavy, "audit_heavy", critic)
    with pytest.raises(RuntimeError, match="writer down"):
        await heavy.rewrite_heavy(sample_resume, "Python", {}, "en")
    critic.assert_not_awaited()


async def test_critic_failure_fails_closed(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(heavy, "complete_json", AsyncMock(return_value=sample_resume))
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(side_effect=ValueError("audit failed"))
    )
    with pytest.raises(ValueError, match="audit failed"):
        await heavy.rewrite_heavy(sample_resume, "Python", {}, "en")


async def test_critic_version_is_selected_even_if_ats_lower(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = copy.deepcopy(sample_resume)
    draft["additional"]["technicalSkills"].append("SAP")
    monkeypatch.setattr(heavy, "complete_json", AsyncMock(return_value=draft))
    monkeypatch.setattr(
        heavy, "audit_heavy", AsyncMock(return_value=(sample_resume, ["removed SAP"]))
    )
    decisions: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        heavy,
        "trace_heavy_decision",
        lambda stage, **details: decisions.append((stage, details)),
    )
    warnings: list[str] = []
    result = await heavy.rewrite_heavy(
        sample_resume, "SAP", {"required_skills": ["SAP"]}, "en", warnings=warnings
    )
    assert result == sample_resume
    assert warnings == ["Fact check corrected 1 unsupported claim(s)."]
    assert next(details for stage, details in decisions if stage == "heavy_selected")[
        "violations"
    ] == ["removed SAP"]


def test_preserve_heavy_restores_changed_identity_and_novel_numbers(
    sample_resume: dict,
) -> None:
    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["company"] = "Invented employer"
    candidate["workExperience"][0]["description"][0] += " by 999%"
    repaired = heavy.preserve_heavy(sample_resume, candidate)
    assert (
        repaired["workExperience"][0]["company"]
        == sample_resume["workExperience"][0]["company"]
    )
    assert (
        repaired["workExperience"][0]["description"][0]
        == sample_resume["workExperience"][0]["description"][0]
    )


def test_heavy_assessment_is_diagnostic_not_selection(sample_resume: dict) -> None:
    assessment = heavy.assess_heavy(sample_resume, {"required_skills": ["SAP"]})
    assert "SAP" in assessment["missing_required_skills"]
    assert assessment["overall_score"] >= 0


def test_skills_deduplicate_before_limit(
    sample_resume: dict,
) -> None:
    candidate = copy.deepcopy(sample_resume)
    candidate["additional"]["technicalSkills"] = [
        "SQL",
        "PostgreSQL",
        "SQLite",
        "Git",
        "GitHub",
        "ERP/POS",
        "POS",
        *[f"Unique {i}" for i in range(16)],
    ]
    result = heavy.include_supported_ats_skills(candidate, {})["additional"][
        "technicalSkills"
    ]
    assert "SQL" not in result
    assert "POS" not in result
    assert "Git/GitHub" in result
    assert "Unique 15" in result


def test_pipeline_decision_is_written_to_private_jsonl(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import json
    import os

    from app.config import settings
    from app.services.progress import tracked_progress

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "capture_heavy_prompt_traces", True)
    with tracked_progress("heavy-decision-test", "heavy_fact_check", timed=True):
        heavy.trace_heavy_decision(
            "heavy_fact_check", decision="repaired", corrections=2
        )
    path = (
        settings.sqlite_path.parent
        / "heavy_prompt_traces"
        / "heavy-decision-test.jsonl"
    )
    event = json.loads(path.read_text())
    assert event["event"] == "heavy_decision"
    assert event["corrections"] == 2
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
