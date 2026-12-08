"""Orchestrates harness bullet selection: score (LLM) -> select -> fit (code)."""

import asyncio
import logging
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from app.ai_budget import AIOperationDeadlineExceeded, remaining_timeout
from app.schemas.models import BulletSelectionSummary, PageFitSettings
from app.services.bullet_scoring import score_bullets
from app.services.bullet_selector import (
    PageFitStatus,
    PageMeasureError,
    count_bullets,
    drop_irrelevant_projects,
    fit_to_page_limit,
    select_bullets,
)
from app.services.page_fit import measure_page_count, page_limit

logger = logging.getLogger(__name__)

BULLET_SCORING_FALLBACK_WARNING = (
    "Bullet relevance scoring fell back to keyword matching"
)
PAGE_FIT_OVER_WARNING = (
    "Resume still exceeds the page limit after removing low-relevance projects and "
    "condensing lower-priority work experience"
)
PAGE_FIT_UNAVAILABLE_WARNING = "Page fit skipped: the resume could not be rendered"
PAGE_FIT_FINAL_OVER_WARNING = (
    "Tailored resume may run slightly over the page limit after rewriting"
)
# Operation budget held back from every page render for the stages that follow it.
FINAL_CHECK_RESERVE_SECONDS = 10
# Page fit may spend at most min(ceiling, share of the remaining budget) rendering,
# so the LLM stages after it keep their budget on slow machines.
PAGE_FIT_TOTAL_BUDGET_SECONDS = 60
PAGE_FIT_BUDGET_SHARE = 0.25
# Avoid moving an LLM call later in the operation unless enough time remains
# for it after a page-fit preflight reports that trimming is needed.
BULLET_SCORE_PREFLIGHT_RESERVE_SECONDS = 60


@dataclass
class SelectionOutcome:
    data: dict[str, Any]
    summary: BulletSelectionSummary
    warnings: list[str] = field(default_factory=list)


async def run_bullet_selection(
    *,
    source_data: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    max_per_entry: int | None,
    page_fit: PageFitSettings | None,
    max_pages: int = 1,
) -> SelectionOutcome:
    limit = page_limit(page_fit, max_pages)
    if page_fit is not None:
        try:
            if remaining_timeout() <= FINAL_CHECK_RESERVE_SECONDS:
                return _unavailable_outcome(source_data, max_per_entry, limit)
        except AIOperationDeadlineExceeded:
            return _unavailable_outcome(source_data, max_per_entry, limit)

    preflight_pages: int | None = None
    preflight_elapsed = 0.0
    can_preflight = False
    if page_fit is not None and limit is not None and max_per_entry is None:
        try:
            remaining = remaining_timeout()
            preflight_allowance = min(
                PAGE_FIT_TOTAL_BUDGET_SECONDS,
                remaining * PAGE_FIT_BUDGET_SHARE,
            )
            can_preflight = (
                remaining
                > preflight_allowance
                + BULLET_SCORE_PREFLIGHT_RESERVE_SECONDS
                + FINAL_CHECK_RESERVE_SECONDS
            )
        except AIOperationDeadlineExceeded:
            can_preflight = False

    if can_preflight:
        preflight_deadline = _page_fit_deadline()
        preflight_started = monotonic()
        try:
            preflight_pages = await _measure_within_budget(
                source_data, page_fit, fit_deadline=preflight_deadline
            )
        except PageMeasureError:
            # A render failure cannot tell us which content to trim. Preserve the
            # draft, as the normal page-fit path does, without scoring every row.
            return _unavailable_outcome(source_data, max_per_entry, limit)
        preflight_elapsed = max(0.0, monotonic() - preflight_started)
    needs_scores = max_per_entry is not None or (
        page_fit is not None and limit is not None
    )
    bullets_before = count_bullets(source_data)
    if needs_scores:
        scores, scoring = await score_bullets(
            source_data, job_description, job_keywords
        )
    else:
        # CV mode measures the page count without trimming; an LLM relevance pass
        # cannot change that result, so avoid spending a model call.
        scores, scoring = {}, "skipped"
    filtered_data = source_data
    irrelevant_projects_removed = 0
    if scoring == "llm" and limit is not None:
        filtered_data, scores, irrelevant_projects_removed = drop_irrelevant_projects(
            source_data, scores
        )
    selection = select_bullets(filtered_data, scores, max_per_entry)
    warnings: list[str] = []
    if scoring == "keyword_fallback":
        warnings.append(BULLET_SCORING_FALLBACK_WARNING)
    if preflight_pages is not None and preflight_pages <= limit:
        return SelectionOutcome(
            data=selection.data,
            summary=BulletSelectionSummary(
                max_per_entry=max_per_entry,
                max_pages=limit,
                bullets_before=bullets_before,
                bullets_after=count_bullets(selection.data),
                removed_entries=irrelevant_projects_removed,
                scoring=scoring,
                page_fit="trimmed" if irrelevant_projects_removed else "fits",
                final_pages=preflight_pages,
            ),
            warnings=warnings,
        )

    data = selection.data
    status: PageFitStatus = "skipped"
    trimmed = 0
    condensed_entries = 0
    removed_entries = 0
    pages: int | None = None
    if page_fit is not None:
        # The original render happened after scoring. Restore its elapsed time
        # so a trim run gets the same remaining fit budget as before preflight.
        fit_deadline = _page_fit_deadline(preflight_elapsed)

        async def measure(draft: dict[str, Any]) -> int:
            return await _measure_within_budget(
                draft, page_fit, fit_deadline=fit_deadline
            )

        fit = await fit_to_page_limit(
            selection.data,
            selection.scores,
            measure,
            max_pages=limit,
            initial_pages=(
                preflight_pages if not irrelevant_projects_removed else None
            ),
        )
        data, status, trimmed, pages = fit.data, fit.status, fit.trimmed, fit.pages
        if status == "fits" and irrelevant_projects_removed:
            status = "trimmed"
        condensed_entries = fit.condensed_entries
        removed_entries = irrelevant_projects_removed + fit.removed_entries
        if status == "over":
            warnings.append(PAGE_FIT_OVER_WARNING)
        elif status == "unavailable":
            warnings.append(PAGE_FIT_UNAVAILABLE_WARNING)
    summary = BulletSelectionSummary(
        max_per_entry=max_per_entry,
        max_pages=limit if page_fit is not None else None,
        bullets_before=bullets_before,
        bullets_after=count_bullets(data),
        trimmed_for_fit=trimmed,
        condensed_entries=condensed_entries,
        removed_entries=removed_entries,
        scoring=scoring,
        page_fit=status,
        final_pages=pages,
    )
    return SelectionOutcome(data=data, summary=summary, warnings=warnings)


def _unavailable_outcome(
    source_data: dict[str, Any], max_per_entry: int | None, limit: int | None
) -> SelectionOutcome:
    """Leave the resume intact when the request budget cannot cover AI scoring."""
    return SelectionOutcome(
        data=source_data,
        summary=BulletSelectionSummary(
            max_per_entry=max_per_entry,
            max_pages=limit,
            bullets_before=count_bullets(source_data),
            bullets_after=count_bullets(source_data),
            scoring="skipped",
            page_fit="unavailable",
            final_pages=None,
        ),
        warnings=[PAGE_FIT_UNAVAILABLE_WARNING],
    )


def _page_fit_deadline(remaining_bonus_seconds: float = 0.0) -> float:
    """Monotonic time at which page fit stops rendering, fixed when fitting starts."""
    try:
        share = (remaining_timeout() + remaining_bonus_seconds) * PAGE_FIT_BUDGET_SHARE
    except AIOperationDeadlineExceeded:
        share = 0.0
    return monotonic() + min(PAGE_FIT_TOTAL_BUDGET_SECONDS, share)


async def _measure_within_budget(
    data: dict[str, Any],
    page_fit: PageFitSettings,
    fit_deadline: float | None = None,
) -> int:
    """Render inside the operation budget, holding back the reserve for later stages.

    Raises PageMeasureError when no budget is left or the render outlives it, so
    a slow render degrades page fit instead of failing the whole operation.
    ``fit_deadline`` also bounds the render by page fit's total time cap.
    """
    try:
        budget = remaining_timeout() - FINAL_CHECK_RESERVE_SECONDS
    except AIOperationDeadlineExceeded as e:
        raise PageMeasureError("No operation budget left to render the draft") from e
    if fit_deadline is not None:
        fit_left = fit_deadline - monotonic()
        if fit_left <= 0:
            raise PageMeasureError("Page-fit render time cap spent")
        budget = min(budget, fit_left)
    if budget <= 0:
        raise PageMeasureError("No operation budget left to render the draft")
    try:
        return await asyncio.wait_for(measure_page_count(data, page_fit), budget)
    except AIOperationDeadlineExceeded:
        raise  # a TimeoutError subclass, but it ends the operation, not just the render
    except TimeoutError as e:
        logger.warning("Draft page measurement exceeded its %.2fs budget", budget)
        raise PageMeasureError("Draft render exceeded the operation budget") from e


async def final_page_check(
    data: dict[str, Any], page_fit: PageFitSettings
) -> int | None:
    """Page count of the rewritten result; None when it cannot be rendered in budget."""
    try:
        return await _measure_within_budget(data, page_fit)
    except PageMeasureError as e:
        logger.warning("Final page check skipped: %s", e)
        return None
