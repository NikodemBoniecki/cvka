"""The critique-and-rewrite loop (LLM mocked)."""

from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.writing import WritingFinding, WritingReport
from app.services.writing_loop import finalized_writing_report, run_writing_loop

WEAK = "Responsible for migrating 12 services to Kubernetes"
PLAIN = "Built the internal search page"


def _resume() -> dict:
    return {
        "summary": "Platform engineer.",
        "workExperience": [
            {
                "title": "Engineer",
                "company": "Acme",
                "years": "2020 - 2023",
                "description": [WEAK, PLAIN],
                "descriptionStyles": ["bullet", "bullet"],
            }
        ],
        "additional": {"technicalSkills": ["Kubernetes"]},
    }


def _change(path: str, original: str, value: str) -> dict:
    return {
        "path": path,
        "action": "replace",
        "original": original,
        "value": value,
        "reason": "rubric",
    }


def _llm(*responses: dict) -> AsyncMock:
    return AsyncMock(side_effect=list(responses))


@pytest.mark.asyncio
async def test_rewrites_a_line_with_all_soft_findings() -> None:
    original = (
        "Leveraged the internal search page to improve workflows across multiple "
        "teams while maintaining documentation and coordinating ongoing operational "
        "updates with engineering partners throughout each release cycle and "
        "responding to requests from other departments across the wider organization"
    )
    rewritten = (
        "Used the internal search page to coordinate operational updates and "
        "maintain release documentation with engineering partners"
    )
    resume = {
        "workExperience": [
            {
                "description": [original],
                "descriptionStyles": ["bullet"],
            }
        ]
    }
    llm = _llm(
        {"bullets": []},
        {"changes": [_change("workExperience[0].description[0]", original, rewritten)]},
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(resume, language="en")

    prompt = llm.await_args_list[1].kwargs["prompt"]
    assert "ai_phrase" in prompt
    assert "long_bullet" in prompt
    assert result.data["workExperience"][0]["description"][0] == rewritten
    assert result.report.rewritten_paths == ["workExperience[0].description[0]"]


@pytest.mark.asyncio
async def test_rewrites_a_weak_opener_and_keeps_its_facts() -> None:
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                _change(
                    "workExperience[0].description[0]",
                    WEAK,
                    "Migrated 12 services to Kubernetes, ending hand-run deploys",
                )
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    rows = result.data["workExperience"][0]["description"]
    assert rows[0] == "Migrated 12 services to Kubernetes, ending hand-run deploys"
    assert rows[1] == PLAIN
    assert result.report.rewritten_paths == ["workExperience[0].description[0]"]
    assert not any(f.rule == "weak_opener" for f in result.report.findings)
    assert llm.await_count == 2


@pytest.mark.asyncio
async def test_splits_a_flagged_wall_of_text_into_two_fact_checked_bullets() -> None:
    original = (
        "Built the booking system and trained staff on it, then managed customer calls"
    )
    first = "Built the booking system and trained staff on it"
    second = "Managed customer calls"
    resume = {
        "workExperience": [
            {
                "description": [original, "Handled weekly reports"],
                "descriptionStyles": ["plain", "bullet"],
            }
        ]
    }
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "workExperience[0].description[0]",
                    "split_recommended": True,
                    "note": "Separate the system work from customer calls.",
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
    )

    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(resume, language="en")

    entry = result.data["workExperience"][0]
    assert entry["description"] == [first, second, "Handled weekly reports"]
    assert entry["descriptionStyles"] == ["plain", "plain", "bullet"]
    assert result.report.rewritten_paths == ["workExperience[0].description[0]"]
    assert not any(f.rule == "split_recommended" for f in result.report.findings)


@pytest.mark.asyncio
async def test_rejects_split_action_without_critic_flag() -> None:
    original = "Built the booking system and trained staff on it"
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                {
                    "path": "workExperience[0].description[0]",
                    "action": "split",
                    "original": original,
                    "value": ["Built the booking system", "Trained staff on it"],
                    "reason": "Separate responsibilities.",
                }
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.data["workExperience"][0]["description"][0] == WEAK
    assert result.report.rejected_rewrites == 1
    assert result.report.rejection_reasons[0].reason == "not_targeted"


@pytest.mark.asyncio
async def test_drops_a_rewrite_that_invents_a_number() -> None:
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                _change(
                    "workExperience[0].description[0]",
                    WEAK,
                    "Migrated 12 services to Kubernetes, cutting costs 30%",
                )
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.data["workExperience"][0]["description"][0] == WEAK
    assert result.report.rewritten_paths == []
    assert result.report.rejected_rewrites == 1


@pytest.mark.asyncio
async def test_drops_a_rewrite_that_loses_a_skill() -> None:
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                _change(
                    "workExperience[0].description[0]",
                    WEAK,
                    "Migrated 12 services to a container platform",
                )
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.data["workExperience"][0]["description"][0] == WEAK
    assert result.report.rejected_rewrites == 1


@pytest.mark.asyncio
async def test_critic_no_outcome_targets_a_line_the_rules_passed() -> None:
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "workExperience[0].description[1]",
                    "no_outcome": True,
                    "weak_opener": False,
                    "note": "Say who uses the search page.",
                }
            ]
        },
        {
            "changes": [
                _change(
                    "workExperience[0].description[1]",
                    PLAIN,
                    "Built the internal search page the support team uses daily",
                )
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en", known_terms=[])

    prompt = llm.await_args_list[1].kwargs["prompt"]
    assert "workExperience[0].description[1] | no_outcome," in prompt
    assert "workExperience[0].description[0] | weak_opener |" in prompt
    assert "critic_suggestion: Say who uses the search page." in prompt
    assert "workExperience[0].description[1]" in result.report.rewritten_paths
    # A rewritten line's note is not shown any more.
    assert result.report.critic_notes == []


@pytest.mark.asyncio
async def test_identical_rewrite_is_not_marked_as_rewritten_and_keeps_critic_note() -> (
    None
):
    note = "Say who uses the search page."
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "workExperience[0].description[1]",
                    "no_outcome": True,
                    "weak_opener": False,
                    "note": note,
                }
            ]
        },
        {"changes": [_change("workExperience[0].description[1]", PLAIN, PLAIN)]},
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.report.rewritten_paths == []
    assert result.report.critic_notes[0].note == note
    assert result.data["workExperience"][0]["description"][1] == PLAIN


@pytest.mark.asyncio
async def test_rewrite_with_a_hard_rule_is_rejected_before_application() -> None:
    rewrite = "Responsible for implementing 12 services with Kubernetes"
    llm = _llm(
        {"bullets": []},
        {"changes": [_change("workExperience[0].description[0]", WEAK, rewrite)]},
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.data["workExperience"][0]["description"][0] == WEAK
    assert result.report.rejection_reasons[0].reason == "hard_rule"
    assert result.report.rewritten_paths == []


@pytest.mark.asyncio
async def test_rewrite_disabled_still_critiques() -> None:
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "workExperience[0].description[1]",
                    "no_outcome": True,
                    "weak_opener": False,
                    "note": "Say who uses it.",
                }
            ]
        }
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en", rewrite=False)

    assert llm.await_count == 1
    assert result.data == _resume()
    assert [n.note for n in result.report.critic_notes] == ["Say who uses it."]
    assert any(f.rule == "weak_opener" for f in result.report.findings)


@pytest.mark.asyncio
async def test_critic_failure_falls_back_to_rules() -> None:
    llm = AsyncMock(
        side_effect=[
            RuntimeError("provider down"),
            {
                "changes": [
                    _change(
                        "workExperience[0].description[0]",
                        WEAK,
                        "Migrated 12 services to Kubernetes",
                    )
                ]
            },
        ]
    )
    progress: dict[str, str] = {}
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en", progress=progress)

    assert result.report.rewritten_paths == ["workExperience[0].description[0]"]
    assert progress["stage"] == "rewrite_writing"


@pytest.mark.asyncio
async def test_ignores_rewrites_of_lines_that_were_not_targeted() -> None:
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                _change("summary", "Platform engineer.", "Platform engineer at Acme."),
                _change(
                    "workExperience[0].description[0]",
                    WEAK,
                    "Migrated 12 services to Kubernetes — on time",
                ),
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    assert result.data["summary"] == "Platform engineer."
    assert (
        result.data["workExperience"][0]["description"][0]
        == "Migrated 12 services to Kubernetes, on time"
    )
    assert result.report.rejected_rewrites == 1


@pytest.mark.asyncio
async def test_a_rewrite_with_a_shifted_path_is_matched_by_its_original() -> None:
    # Seen live: the model rewrote the right line but labelled the next index.
    llm = _llm(
        {"bullets": []},
        {
            "changes": [
                _change(
                    "workExperience[0].description[1]",
                    WEAK,
                    "Migrated 12 services to Kubernetes, ending hand-run deploys",
                )
            ]
        },
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(_resume(), language="en")

    rows = result.data["workExperience"][0]["description"]
    assert rows == [
        "Migrated 12 services to Kubernetes, ending hand-run deploys",
        PLAIN,
    ]
    assert result.report.rewritten_paths == ["workExperience[0].description[0]"]


@pytest.mark.asyncio
async def test_critic_no_outcome_is_visible_in_findings_and_lowers_score() -> None:
    resume = {
        "summary": "",
        "workExperience": [
            {
                "title": "Engineer",
                "company": "Acme",
                "description": ["Delivered the search platform to 3 teams"],
                "descriptionStyles": ["bullet"],
            }
        ],
    }
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "workExperience[0].description[0]",
                    "no_outcome": True,
                    "weak_opener": False,
                    "note": "Name who uses the platform.",
                }
            ]
        }
    )
    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(resume, language="en", rewrite=False)

    assert result.report.score == 92
    assert any(f.rule == "no_outcome" for f in result.report.findings)
    assert result.report.critic_notes[0].note == "Name who uses the platform."


@pytest.mark.asyncio
async def test_critic_reports_macro_and_contextual_writing_issues() -> None:
    resume = {
        "summary": "Senior React engineer who led teams through cloud migrations.",
        "workExperience": [
            {
                "title": "Engineer",
                "company": "Acme",
                "years": "2022 - 2025",
                "description": [
                    "We participated in quality-focused work across the product.",
                    "Maintained the existing website.",
                ],
            }
        ],
    }
    llm = _llm(
        {
            "bullets": [
                {
                    "path": "summary",
                    "unsupported_summary_claim": True,
                    "note": "The experience does not support React or team leadership.",
                },
                {
                    "path": "workExperience[0].description[0]",
                    "unsupported_summary_claim": True,
                    "unclear_ownership": True,
                    "split_recommended": True,
                    "contextual_fluff": True,
                    "note": "Clarify your role and name concrete quality practices.",
                },
            ]
        },
        {"changes": []},
    )

    with patch("app.services.writing_loop.complete_json", llm):
        result = await run_writing_loop(resume, language="en")

    flagged = {(finding.path, finding.rule) for finding in result.report.findings}
    assert ("summary", "unsupported_summary_claim") in flagged
    assert (
        "workExperience[0].description[0]",
        "unclear_ownership",
    ) in flagged
    assert (
        "workExperience[0].description[0]",
        "split_recommended",
    ) in flagged
    assert (
        "workExperience[0].description[0]",
        "contextual_fluff",
    ) in flagged
    rewrite_prompt = llm.await_args_list[1].kwargs["prompt"]
    assert "unsupported_summary_claim" in rewrite_prompt
    assert "unclear_ownership" in rewrite_prompt
    assert "split_recommended" in rewrite_prompt
    assert "contextual_fluff" in rewrite_prompt
    assert (
        "workExperience[0].description[0]",
        "unsupported_summary_claim",
    ) not in flagged


@pytest.mark.asyncio
async def test_critic_prioritizes_summary_and_two_most_recent_roles() -> None:
    resume = {
        "summary": "Summary priority marker.",
        "workExperience": [
            {
                "title": "Old role",
                "years": "2001 - 2005",
                "description": [f"Old role detail {index}" for index in range(30)],
            },
            {
                "title": "Recent role",
                "years": "2019 - 2022",
                "description": [f"Recent role detail {index}" for index in range(30)],
            },
            {
                "title": "Current role",
                "years": "2023 - present",
                "description": [f"Current role detail {index}" for index in range(30)],
            },
        ],
    }
    llm = _llm({"bullets": []})

    with patch("app.services.writing_loop.complete_json", llm):
        await run_writing_loop(resume, language="en", rewrite=False)

    prompt = llm.await_args.kwargs["prompt"]
    assert prompt.index("summary | Summary priority marker.") < prompt.index(
        "workExperience[2].description[0]"
    )
    assert prompt.index("workExperience[2].description[0]") < prompt.index(
        "workExperience[1].description[0]"
    )
    assert "workExperience[0].description[0]" not in prompt


def test_final_report_keeps_semantic_critic_findings() -> None:
    resume = {
        "summary": "Senior platform engineer leading cloud migrations.",
        "workExperience": [
            {
                "description": ["We deployed the platform."],
                "descriptionStyles": ["bullet"],
            }
        ],
    }
    rules = [
        "unsupported_summary_claim",
        "unclear_ownership",
        "split_recommended",
        "contextual_fluff",
    ]
    report = WritingReport(
        findings=[
            WritingFinding(
                path="summary"
                if rule == rules[0]
                else "workExperience[0].description[0]",
                rule=rule,
                severity="soft",
                excerpt="example",
            )
            for rule in rules
        ]
    )

    result = finalized_writing_report(report, resume, "en")

    assert {finding.rule for finding in result.findings} >= set(rules)
