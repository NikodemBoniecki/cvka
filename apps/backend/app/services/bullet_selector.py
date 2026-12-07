"""Harness-steered bullet selection for tailoring from a long master resume.

The LLM only scores bullets (see bullet_scoring.py). Every include/drop
decision in this module is deterministic and unit-tested.
"""

import copy
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

logger = logging.getLogger(__name__)

SELECTABLE_SECTIONS: tuple[str, ...] = ("workExperience", "personalProjects")
MAX_FIT_RENDERS = 6

BulletKey = tuple[str, int, int]  # (section, entry_index, bullet_index)
PageFitStatus = Literal["fits", "trimmed", "over", "unavailable", "skipped"]


class PageMeasureError(Exception):
    """Raised by a page measurer when the draft cannot be rendered."""


@dataclass
class BulletSelection:
    data: dict[str, Any]
    scores: dict[BulletKey, float]
    bullets_before: int
    bullets_after: int


@dataclass
class FitResult:
    data: dict[str, Any]
    status: PageFitStatus
    trimmed: int
    condensed_entries: int
    removed_entries: int
    pages: int | None
    renders: int


def bullet_path(section: str, entry_index: int, bullet_index: int) -> str:
    """Diff-style path for one bullet, e.g. workExperience[0].description[2]."""
    return f"{section}[{entry_index}].description[{bullet_index}]"


def _entries(
    data: dict[str, Any], section: str
) -> list[tuple[int, dict[str, Any], list[Any]]]:
    entries = data.get(section)
    if not isinstance(entries, list):
        return []
    found: list[tuple[int, dict[str, Any], list[Any]]] = []
    for entry_index, entry in enumerate(entries):
        if isinstance(entry, dict) and isinstance(entry.get("description"), list):
            found.append((entry_index, entry, entry["description"]))
    return found


def iter_bullet_rows(
    data: dict[str, Any],
) -> list[tuple[BulletKey, str, dict[str, Any]]]:
    """Every bullet in the selectable sections with its key, text and entry."""
    rows: list[tuple[BulletKey, str, dict[str, Any]]] = []
    for section in SELECTABLE_SECTIONS:
        for entry_index, entry, description in _entries(data, section):
            for bullet_index, row in enumerate(description):
                rows.append(((section, entry_index, bullet_index), str(row), entry))
    return rows


def count_bullets(data: dict[str, Any]) -> int:
    return len(iter_bullet_rows(data))


def _keep_rows(entry: dict[str, Any], keep: list[int]) -> None:
    rows = entry["description"]
    styles = entry.get("descriptionStyles")
    entry["description"] = [rows[i] for i in keep]
    if isinstance(styles, list):
        entry["descriptionStyles"] = [
            styles[i] if i < len(styles) else "bullet" for i in keep
        ]


def select_bullets(
    data: dict[str, Any],
    scores: dict[BulletKey, float],
    max_per_entry: int | None,
) -> BulletSelection:
    """Keep the top-N bullets per entry by (score desc, index asc), in original order.

    ``max_per_entry=None`` keeps every bullet (scores are still carried over for
    page fitting).
    """
    result = copy.deepcopy(data)
    new_scores: dict[BulletKey, float] = {}
    before = 0
    after = 0
    for section in SELECTABLE_SECTIONS:
        for entry_index, entry, description in _entries(result, section):
            before += len(description)
            ranked = sorted(
                range(len(description)),
                key=lambda i: (-scores.get((section, entry_index, i), 0.0), i),
            )
            keep = sorted(ranked[:max_per_entry])
            if len(keep) < len(description):
                _keep_rows(entry, keep)
            for new_index, old_index in enumerate(keep):
                new_scores[(section, entry_index, new_index)] = scores.get(
                    (section, entry_index, old_index), 0.0
                )
            after += len(keep)
    return BulletSelection(result, new_scores, before, after)


def trim_order(data: dict[str, Any], scores: dict[BulletKey, float]) -> list[BulletKey]:
    """Drop lower-scored bullets first, preserving entry identities for now."""
    counts: dict[tuple[str, int], int] = {}
    entry_scores: dict[tuple[str, int], list[float]] = {}
    candidates: list[tuple[int, str, int, int]] = []
    for section_rank, section in enumerate(SELECTABLE_SECTIONS):
        for entry_index, entry, description in _entries(data, section):
            # A condensed entry renders as one line, so dropping its bullets saves nothing.
            if not description or entry.get("condensed"):
                continue
            counts[(section, entry_index)] = len(description)
            entry_scores[(section, entry_index)] = [
                scores.get((section, entry_index, i), 0.0)
                for i in range(len(description))
            ]
            candidates.extend(
                (section_rank, section, entry_index, i) for i in range(len(description))
            )

    def key(candidate: tuple[int, str, int, int]) -> tuple[float, float, int, int, int]:
        section_rank, section, entry_index, bullet_index = candidate
        values = entry_scores[(section, entry_index)]
        relevance = sum(values) / len(values)
        return (
            relevance,
            values[bullet_index],
            -section_rank,
            -entry_index,
            -bullet_index,
        )

    order: list[BulletKey] = []
    for _rank, section, entry_index, bullet_index in sorted(candidates, key=key):
        if counts[(section, entry_index)] > 1:
            counts[(section, entry_index)] -= 1
            order.append((section, entry_index, bullet_index))
    return order


def entry_drop_order(
    data: dict[str, Any], scores: dict[BulletKey, float]
) -> list[tuple[str, int]]:
    """Order whole entries from least to most relevant, retaining the best one."""
    entries: list[tuple[float, int, int, str, int]] = []
    section_rank = {section: index for index, section in enumerate(SELECTABLE_SECTIONS)}
    for section in SELECTABLE_SECTIONS:
        for entry_index, _entry, description in _entries(data, section):
            relevance = _entry_relevance(section, entry_index, description, scores)
            entries.append(
                (relevance, -section_rank[section], -entry_index, section, entry_index)
            )
    entries.sort()
    return [(section, entry_index) for _, _, _, section, entry_index in entries[:-1]]


def condense_order(
    data: dict[str, Any], scores: dict[BulletKey, float]
) -> list[tuple[str, int]]:
    """Order entries to render as metadata-only lines after bullet trimming."""
    candidates: list[tuple[float, int, int, str, int]] = []
    for section_rank, section in enumerate(SELECTABLE_SECTIONS):
        for entry_index, entry, description in _entries(data, section):
            if entry.get("condensed"):
                continue
            relevance = _entry_relevance(section, entry_index, description, scores)
            candidates.append(
                (relevance, -section_rank, -entry_index, section, entry_index)
            )
    candidates.sort()
    return [(section, entry_index) for _, _, _, section, entry_index in candidates]


def _entry_relevance(
    section: str,
    entry_index: int,
    description: list[Any],
    scores: dict[BulletKey, float],
) -> float:
    """Use the whole entry's average relevance, not its single best bullet."""
    if not description:
        return 0.0
    return sum(
        scores.get((section, entry_index, index), 0.0)
        for index in range(len(description))
    ) / len(description)


def drop_bullets(data: dict[str, Any], drops: list[BulletKey]) -> dict[str, Any]:
    """Return a copy without the given bullets (keys index into ``data``)."""
    result = copy.deepcopy(data)
    dropped: dict[tuple[str, int], set[int]] = {}
    for section, entry_index, bullet_index in drops:
        dropped.setdefault((section, entry_index), set()).add(bullet_index)
    for (section, entry_index), indices in dropped.items():
        entry = result[section][entry_index]
        keep = [i for i in range(len(entry["description"])) if i not in indices]
        _keep_rows(entry, keep)
    return result


def apply_trim_actions(
    data: dict[str, Any],
    bullet_drops: list[BulletKey],
    condensed_entries: list[tuple[str, int]],
    entry_drops: list[tuple[str, int]],
) -> dict[str, Any]:
    """Trim bullets, condense entries, then remove entries as a last resort."""
    result = drop_bullets(data, bullet_drops)
    for section, entry_index in condensed_entries:
        entries = result.get(section)
        if (
            isinstance(entries, list)
            and 0 <= entry_index < len(entries)
            and isinstance(entries[entry_index], dict)
        ):
            entries[entry_index]["condensed"] = True
    for section in SELECTABLE_SECTIONS:
        removed = {
            entry_index
            for drop_section, entry_index in entry_drops
            if drop_section == section
        }
        entries = result.get(section)
        if isinstance(entries, list) and removed:
            result[section] = [
                entry for index, entry in enumerate(entries) if index not in removed
            ]
    return result


async def fit_to_page_limit(
    data: dict[str, Any],
    scores: dict[BulletKey, float],
    measure: Callable[[dict[str, Any]], Awaitable[int]],
    max_pages: int | None = 1,
    max_renders: int = MAX_FIT_RENDERS,
    initial_pages: int | None = None,
) -> FitResult:
    """Drop the fewest ranked bullets so the rendered draft fits ``max_pages``.

    With ``max_pages=None`` (no cap) nothing is dropped; the draft is measured once.

    Page count is monotonic in the number of drops, so binary search over k.
    When even the maximum trim (one bullet per entry) spills over the limit,
    the draft is returned untrimmed: gutting every entry gains nothing.
    """
    bullet_order = trim_order(data, scores)
    condensed_order = condense_order(data, scores)
    entry_order = entry_drop_order(data, scores)
    action_count = len(bullet_order) + len(condensed_order) + len(entry_order)
    renders = 1 if initial_pages is not None else 0

    async def pages_for(k: int) -> int:
        nonlocal renders
        renders += 1
        bullet_count = min(k, len(bullet_order))
        condensed_count = min(max(0, k - len(bullet_order)), len(condensed_order))
        entry_count = max(0, k - len(bullet_order) - len(condensed_order))
        return await measure(
            apply_trim_actions(
                data,
                bullet_order[:bullet_count],
                condensed_order[:condensed_count],
                entry_order[:entry_count],
            )
        )

    try:
        base_pages = initial_pages if initial_pages is not None else await pages_for(0)
        if max_pages is None or base_pages <= max_pages:
            return FitResult(copy.deepcopy(data), "fits", 0, 0, 0, base_pages, renders)
        if not action_count:
            return FitResult(copy.deepcopy(data), "over", 0, 0, 0, base_pages, renders)
        top = action_count
        top_pages = await pages_for(top)
        if top_pages > max_pages:
            most_trimmed = apply_trim_actions(
                data, bullet_order, condensed_order, entry_order
            )
            return FitResult(
                most_trimmed,
                "over",
                count_bullets(data) - count_bullets(most_trimmed),
                len(condensed_order),
                len(entry_order),
                top_pages,
                renders,
            )
        low, high, high_pages = 0, top, top_pages
        try:
            while high - low > 1 and renders < max_renders:
                mid = (low + high) // 2
                mid_pages = await pages_for(mid)
                if mid_pages <= max_pages:
                    high, high_pages = mid, mid_pages
                else:
                    low = mid
        except PageMeasureError as e:
            # A fitting trim is already known; keep the smallest one measured.
            logger.warning(
                "Page fit search stopped early; keeping trim %d: %s", high, e
            )
        bullet_count = min(high, len(bullet_order))
        condensed_count = min(max(0, high - len(bullet_order)), len(condensed_order))
        entry_count = max(0, high - len(bullet_order) - len(condensed_order))
        fitted = apply_trim_actions(
            data,
            bullet_order[:bullet_count],
            condensed_order[:condensed_count],
            entry_order[:entry_count],
        )
        return FitResult(
            fitted,
            "trimmed",
            count_bullets(data) - count_bullets(fitted),
            condensed_count,
            entry_count,
            high_pages,
            renders,
        )
    except PageMeasureError as e:
        logger.warning("Page fit skipped; draft could not be measured: %s", e)
        return FitResult(copy.deepcopy(data), "unavailable", 0, 0, 0, None, renders)
