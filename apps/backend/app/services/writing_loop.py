"""Critique-and-rewrite loop that improves resume writing without new facts.

Code rules plus an AI critic find problems; every line with a finding gets one
AI rewrite that addresses all findings on that line. Rewrites are verified
diffs; every rewrite must pass the fact check or it is dropped; the code rules
then score the result. The loop never adds bullets and never invents numbers.
"""

import copy
import json
import logging
from dataclasses import dataclass
from typing import Any, Literal

from app.ai_budget import AIOperationDeadlineExceeded
from app.ai_limits import PromptSizeError
from app.llm import complete_json, get_llm_config, get_model_name, get_safe_max_tokens
from app.prompts.templates import get_language_name
from app.prompts.writing import (
    WRITING_CRITIQUE_PROMPT,
    WRITING_HEAVY_MODE_RULE,
    WRITING_REWRITE_PROMPT,
    WRITING_RUBRIC,
)
from app.schemas.models import ImproveDiffResult, ResumeChange
from app.schemas.writing import (
    CriticNote,
    RewriteRejection,
    WritingFinding,
    WritingReport,
    WritingScoreDimensions,
)
from app.services.improver import _resolve_path, _sanitize_user_input, apply_diffs
from app.services.writing_quality import (
    check_writing,
    fact_violations,
    iter_writing_units,
    path_for_original,
    prioritized_writing_units,
    scrub_em_dashes,
    writing_score,
    writing_score_dimensions,
)

logger = logging.getLogger(__name__)

# Bound prompt and response size while prioritizing the summary and recent roles.
MAX_LINES = 60
_CRITIC_FINDING_SEVERITY = {
    "no_outcome": "soft",
    "weak_opener": "hard",
    "unsupported_summary_claim": "soft",
    "unclear_ownership": "soft",
    "split_recommended": "soft",
    "contextual_fluff": "soft",
}


def _excerpt(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


@dataclass
class WritingLoopResult:
    data: dict[str, Any]
    report: WritingReport


def _validate_critique(result: dict[str, Any]) -> dict[str, Any]:
    bullets = result.get("bullets")
    if not isinstance(bullets, list):
        raise ValueError("Critique response is missing 'bullets'")
    cleaned: list[dict[str, Any]] = []
    for item in bullets:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            cleaned.append(
                {
                    "path": item["path"],
                    **{
                        rule: item.get(rule) is True
                        for rule in _CRITIC_FINDING_SEVERITY
                    },
                    "note": str(item.get("note") or "").strip()[:240],
                }
            )
    return {"bullets": cleaned}


def _validate_rewrite(result: dict[str, Any]) -> dict[str, Any]:
    if "changes" not in result:
        raise ValueError("Rewrite response is missing 'changes'")
    return ImproveDiffResult.model_validate(
        {"changes": result["changes"], "strategy_notes": ""}
    ).model_dump()


async def critique_writing(
    data: dict[str, Any], language: str
) -> dict[str, dict[str, Any]]:
    """Ask the AI critic which lines break the rubric. Keyed by path."""
    units = prioritized_writing_units(data)[:MAX_LINES]
    if not units:
        return {}
    known = {path for path, _ in units}
    prompt = WRITING_CRITIQUE_PROMPT.format(
        rubric=WRITING_RUBRIC,
        output_language=get_language_name(language),
        bullets="\n".join(
            f"{path} | {_sanitize_user_input(text)}" for path, text in units
        ),
    )
    config = get_llm_config()
    result = await complete_json(
        prompt=prompt,
        system_prompt="You are a strict resume reviewer. Output only valid JSON.",
        max_tokens=min(
            4096, get_safe_max_tokens(get_model_name(config), config=config)
        ),
        schema_type="diff",
        response_validator=_validate_critique,
    )
    return {
        item["path"]: item
        for item in _validate_critique(result)["bullets"]
        if item["path"] in known
    }


async def rewrite_writing(
    data: dict[str, Any],
    targets: list[tuple[str, str, list[str]]],
    language: str,
    *,
    heavy: bool = False,
) -> list[ResumeChange]:
    """Ask for one rewrite per target line, as verifiable replace diffs."""
    prompt = WRITING_REWRITE_PROMPT.format(
        rubric=WRITING_RUBRIC,
        output_language=get_language_name(language),
        mode_rule=WRITING_HEAVY_MODE_RULE if heavy else "",
        resume=json.dumps(
            {
                key: data.get(key)
                for key in (
                    "summary",
                    "workExperience",
                    "personalProjects",
                    "additional",
                )
            },
            ensure_ascii=False,
        ),
        targets="\n".join(
            f"{path} | {', '.join(problems)} | {_sanitize_user_input(text)}"
            for path, text, problems in targets
        ),
    )
    config = get_llm_config()
    result = await complete_json(
        prompt=prompt,
        system_prompt="You are an expert resume writer. Output only valid JSON.",
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        schema_type="diff",
        response_validator=_validate_rewrite,
    )
    return ImproveDiffResult.model_validate(_validate_rewrite(result)).changes


def _known_terms(data: dict[str, Any], extra: list[str]) -> list[str]:
    additional = data.get("additional")
    skills = additional.get("technicalSkills") if isinstance(additional, dict) else []
    terms = [s for s in skills or [] if isinstance(s, str)] + list(extra)
    return list(dict.fromkeys(t for t in terms if t.strip()))


def _problems(
    path: str, findings: list[WritingFinding], critic: dict[str, dict[str, Any]]
) -> list[str]:
    # Soft findings are still actionable writing issues. Passing only hard
    # findings here meant the button silently ignored most of the report.
    problems = [f.rule for f in findings if f.path == path]
    item = critic.get(path)
    if item:
        for rule in _CRITIC_FINDING_SEVERITY:
            if (
                item[rule]
                and rule not in problems
                and (rule != "unsupported_summary_claim" or path == "summary")
            ):
                problems.append(rule)
        if item["note"]:
            problems.append(f"critic_suggestion: {_sanitize_user_input(item['note'])}")
    return problems


def _append_critic_findings(
    findings: list[WritingFinding],
    critic: dict[str, dict[str, Any]],
    texts: dict[str, str],
    *,
    skip_paths: set[str] | None = None,
) -> None:
    """Merge validated semantic findings into the deterministic report."""
    existing = {(finding.path, finding.rule) for finding in findings}
    skipped = skip_paths or set()
    for path, item in critic.items():
        if path in skipped or path not in texts:
            continue
        for rule, severity in _CRITIC_FINDING_SEVERITY.items():
            if rule == "unsupported_summary_claim" and path != "summary":
                continue
            if item[rule] and (path, rule) not in existing:
                findings.append(
                    WritingFinding(
                        path=path,
                        rule=rule,
                        severity=severity,
                        excerpt=_excerpt(texts[path]),
                    )
                )
                existing.add((path, rule))


async def run_writing_loop(
    data: dict[str, Any],
    *,
    language: str,
    rewrite: bool = True,
    heavy: bool = False,
    known_terms: list[str] | None = None,
    progress: dict[str, str] | None = None,
    raise_errors: bool = False,
) -> WritingLoopResult:
    """Critique ``data`` and rewrite every line with findings once.

    By default a failed AI call never fails the caller: the loop keeps the
    data it had and reports what the code rules found. ``raise_errors`` makes
    the failure propagate instead (the standalone action reports it).
    """
    current = copy.deepcopy(data)
    findings = check_writing(current, language)
    critic: dict[str, dict[str, Any]] = {}
    if progress is not None:
        progress["stage"] = "critique_writing"
    try:
        critic = await critique_writing(current, language)
    except (AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        if raise_errors:
            raise
        logger.warning("Writing critique failed, using code rules only: %s", e)

    initial_findings = list(findings)
    current_texts = dict(iter_writing_units(current))
    _append_critic_findings(initial_findings, critic, current_texts)
    before_score = writing_score(current, initial_findings)

    targets: list[tuple[str, str, list[str]]] = []
    texts = dict(iter_writing_units(current))
    priority = {
        path: index
        for index, (path, _) in enumerate(prioritized_writing_units(current))
    }
    candidate_paths = [finding.path for finding in findings] + [
        path
        for path, item in critic.items()
        if any(item[rule] for rule in _CRITIC_FINDING_SEVERITY) or item["note"]
    ]
    for path in sorted(
        dict.fromkeys(candidate_paths),
        key=lambda candidate: priority.get(candidate, MAX_LINES),
    )[:MAX_LINES]:
        problems = _problems(path, findings, critic)
        if problems and path in texts:
            targets.append((path, texts[path], problems))

    rewritten: list[str] = []
    rejection_reasons: list[RewriteRejection] = []

    def reject(
        path: str,
        reason: Literal[
            "invalid_change",
            "not_targeted",
            "duplicate",
            "invalid_text",
            "fact_check",
            "hard_rule",
            "apply_refused",
        ],
    ) -> None:
        rejection_reasons.append(RewriteRejection(path=path, reason=reason))

    if rewrite and targets:
        if progress is not None:
            progress["stage"] = "rewrite_writing"
        terms = _known_terms(current, known_terms or [])
        target_paths = {path for path, _, _ in targets}
        try:
            changes = await rewrite_writing(current, targets, language, heavy=heavy)
        except (AIOperationDeadlineExceeded, PromptSizeError):
            raise
        except Exception as e:
            if raise_errors:
                raise
            logger.warning("Writing rewrite failed, keeping the critiqued text: %s", e)
            changes = []
        accepted: list[ResumeChange] = []
        for change in changes:
            change = change.model_copy(
                update={
                    "path": path_for_original(current, change.original, change.path)
                }
            )
            if change.action not in ("replace", "split"):
                reject(change.path, "invalid_change")
                continue
            if change.path not in target_paths:
                reject(change.path, "not_targeted")
                continue
            if any(c.path == change.path for c in accepted):
                reject(change.path, "duplicate")
                continue
            path_problems = _problems(change.path, findings, critic)
            is_flagged_split = "split_recommended" in path_problems
            if change.action == "split" and not is_flagged_split:
                reject(change.path, "not_targeted")
                continue
            if change.action == "replace" and not isinstance(change.value, str):
                reject(change.path, "invalid_text")
                continue
            if change.action == "split" and (
                not isinstance(change.value, list)
                or not 2 <= len(change.value) <= 3
                or not all(isinstance(row, str) and row.strip() for row in change.value)
            ):
                reject(change.path, "invalid_text")
                continue
            before, resolved = _resolve_path(current, change.path)
            after = (
                [scrub_em_dashes(row) for row in change.value]
                if change.action == "split" and isinstance(change.value, list)
                else scrub_em_dashes(change.value)
            )
            after_text = " ".join(after) if isinstance(after, list) else after
            if not resolved or not isinstance(before, str) or not after_text:
                reject(change.path, "invalid_text")
                continue
            if after_text.strip() == before.strip():
                # An unchanged proposal is neither a rewrite nor a rejection.
                continue
            violations = fact_violations(before, after_text, known_terms=terms)
            if violations:
                logger.info(
                    "Writing rewrite dropped at %s: %s", change.path, violations
                )
                reject(change.path, "fact_check")
                continue
            # A rewrite cannot trade one hard problem for another. Use the same
            # language-aware deterministic checks before applying the diff.
            candidate_checks = [
                finding
                for candidate in (after if isinstance(after, list) else [after])
                for finding in check_writing(
                    {"summary": candidate}
                    if change.path == "summary"
                    else {"workExperience": [{"description": [candidate]}]},
                    language,
                )
            ]
            if any(finding.severity == "hard" for finding in candidate_checks):
                reject(change.path, "hard_rule")
                continue
            accepted.append(change.model_copy(update={"value": after}))
        if accepted:
            current, applied, refused = apply_diffs(
                current, accepted, allow_bullet_split=True
            )
            rewritten = [change.path for change in applied]
            rejection_reasons.extend(
                RewriteRejection(path=change.path, reason="apply_refused")
                for change in refused
            )

    final_findings = check_writing(current, language)
    final_texts = dict(iter_writing_units(current))
    _append_critic_findings(
        final_findings, critic, final_texts, skip_paths=set(rewritten)
    )
    notes = [
        CriticNote(path=path, note=item["note"])
        for path, item in critic.items()
        if item["note"] and path not in rewritten
    ]
    report = WritingReport(
        score=writing_score(current, final_findings),
        before_score=before_score,
        findings=final_findings,
        critic_notes=notes,
        rewritten_paths=rewritten,
        rejected_rewrites=len(rejection_reasons),
        rejection_reasons=rejection_reasons,
        score_dimensions=writing_score_dimensions(current, final_findings),
    )
    return WritingLoopResult(data=current, report=report)


def finalized_writing_report(
    report: WritingReport | None,
    data: dict[str, Any],
    language: str,
    baseline: dict[str, Any] | None = None,
) -> WritingReport:
    """Rescore ``data`` (after the preservation layer) and add the baseline score.

    Keeps the loop's critic notes and rewrite counts; ``report`` is None when
    the loop did not run, and then only the code rules report.
    """
    findings = check_writing(data, language)
    base = report or WritingReport()
    before = (
        base.before_score
        if report is not None
        else (
            writing_score(baseline, check_writing(baseline, language))
            if baseline is not None
            else None
        )
    )
    findings.extend(
        finding
        for finding in base.findings
        if finding.rule
        in {
            "no_outcome",
            "weak_opener",
            "unsupported_summary_claim",
            "unclear_ownership",
            "split_recommended",
            "contextual_fluff",
        }
        and finding.path not in base.rewritten_paths
        and finding.path in dict(iter_writing_units(data))
        and (finding.path, finding.rule) not in {(f.path, f.rule) for f in findings}
    )
    return base.model_copy(
        update={
            "score": writing_score(data, findings),
            "findings": findings,
            "before_score": before,
            "score_dimensions": WritingScoreDimensions(
                **writing_score_dimensions(data, findings)
            ),
        }
    )
