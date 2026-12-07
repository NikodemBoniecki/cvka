"""Resume improvement service using LLM."""

import copy
import json
import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Callable

from app.llm import (
    complete_json,
    get_llm_config,
    get_model_name,
    get_safe_max_tokens,
)
from app.prompts import (
    CRITICAL_TRUTHFULNESS_RULES,
    DEFAULT_IMPROVE_PROMPT_ID,
    DIFF_COMPLETION_PROMPT,
    DIFF_FIXED_ROWS_INSTRUCTION,
    DIFF_IMPROVE_PROMPT,
    DIFF_STRATEGY_INSTRUCTIONS,
    EXTRACT_KEYWORDS_PROMPT,
    IMPROVE_RESUME_PROMPTS,
    SKILL_TARGET_PLAN_PROMPT,
    get_language_name,
)
from app.prompts.templates import IMPROVE_SCHEMA_EXAMPLE
from app.schemas import ResumeData, ResumeDiffSummary, ResumeFieldDiff
from app.schemas.models import (
    SKILL_ROW_BREAK,
    ImproveDiffResult,
    ResumeChange,
    has_skill_row_layout,
    skill_names,
    skills_end_in_open_label,
)
from app.services.ats_matching import skill_phrase_matches
from app.services.parser import has_meaningful_resume_content
from app.services.text_match import keyword_in_text, normalize_skill_key
from app.services.writing_quality import fact_violations

logger = logging.getLogger(__name__)

# LLM-011: Prompt injection patterns to sanitize
_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"disregard\s+(all\s+)?above",
    r"forget\s+(everything|all)",
    r"new\s+instructions?:",
    r"system\s*:",
    r"<\s*/?\s*system\s*>",
    r"\[\s*INST\s*\]",
    r"\[\s*/\s*INST\s*\]",
]


def _validate_string_list_field(
    result: dict[str, Any],
    field: str,
) -> list[str]:
    """Return a normalized required list of non-empty strings."""
    value = result.get(field)
    if not isinstance(value, list):
        raise ValueError(f"LLM response requires a '{field}' list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"LLM response field '{field}' must contain text")
    return [item.strip() for item in value]


def _validate_keyword_result(result: dict[str, Any]) -> dict[str, Any]:
    """Validate keyword fields consumed by tailoring while allowing sparse output."""
    validated = dict(result)
    target_language = result.get("target_language", "pl")
    if not isinstance(target_language, str) or not re.fullmatch(
        r"[A-Za-z]{2}(?:-[A-Za-z]{2,8})?", target_language.strip()
    ):
        target_language = "pl"
    validated["target_language"] = target_language.strip().split("-")[0].lower()
    categories = result.get("requirement_categories")
    if isinstance(categories, dict):
        fields = (
            "hard_skills_and_tools",
            "responsibilities_and_processes",
            "behavioral_traits",
            "logistics_and_conditions",
        )
        seen: set[str] = set()
        validated_categories: dict[str, list[str]] = {}
        for field in fields:
            values = _validate_string_list_field(categories, field)
            validated_categories[field] = []
            for value in values:
                if value.casefold() not in seen:
                    validated_categories[field].append(value)
                    seen.add(value.casefold())
        validated["requirement_categories"] = validated_categories
    if not isinstance(result.get("clean_role_title", ""), str):
        validated["clean_role_title"] = ""
    for field in ("required_skills", "preferred_skills", "keywords"):
        validated[field] = _validate_string_list_field(result, field)
    if "requirement_categories" in validated:
        excluded = {
            value.casefold()
            for value in validated["requirement_categories"]["logistics_and_conditions"]
        }
        for field in ("required_skills", "preferred_skills", "keywords"):
            validated[field] = [
                value for value in validated[field] if value.casefold() not in excluded
            ]
    for field in (
        "experience_requirements",
        "education_requirements",
        "key_responsibilities",
    ):
        if field in result:
            validated[field] = _validate_string_list_field(result, field)
    # Model output sometimes duplicates a year-qualified industry requirement as
    # a skill. It belongs to experience, not to the skills denominator.
    experience = validated.get("experience_requirements", [])
    for field in ("required_skills", "preferred_skills"):
        retained = []
        for skill in validated[field]:
            industry = re.sub(
                r"^(?:doświadczenie\s+w|experience\s+in)\s+",
                "",
                skill,
                flags=re.I,
            )
            repeated_year_requirement = industry != skill and any(
                re.search(r"\b\d+\s*(?:rok|lata|lat|years?|yrs?)\b", item, re.I)
                and industry.casefold() in item.casefold()
                for item in experience
            )
            if repeated_year_requirement:
                continue
            retained.append(skill)
        validated[field] = retained
    return validated


def _validate_diff_result(result: dict[str, Any]) -> dict[str, Any]:
    """Validate an explicit diff result, including a legitimate empty list."""
    if "changes" not in result:
        raise ValueError("LLM diff response is missing 'changes'")
    return ImproveDiffResult.model_validate(result).model_dump()


def _validate_completion_diff_result(
    result: dict[str, Any], allowed_paths: set[str]
) -> dict[str, Any]:
    """Keep completion-pass output within its narrow, runtime path allowlist."""
    validated = _validate_diff_result(result)
    seen_paths: set[str] = set()
    for change in validated["changes"]:
        path = change["path"]
        if change["action"] != "replace":
            raise ValueError("Completion pass only accepts replace changes")
        if path not in allowed_paths:
            raise ValueError("Completion pass returned a path outside its allowlist")
        if path in seen_paths:
            raise ValueError("Completion pass returned a duplicate path")
        if not isinstance(change["original"], str) or not isinstance(
            change["value"], str
        ):
            raise ValueError("Completion pass replacements must contain text")
        seen_paths.add(path)
    missing_paths = allowed_paths - seen_paths
    if missing_paths:
        raise ValueError("Completion pass omitted one or more required paths")
    return validated


def _validate_skill_plan_result(result: dict[str, Any]) -> dict[str, Any]:
    """Validate an explicit skill-target plan without coercing invalid leaves."""
    raw_targets = result.get("target_skills")
    if not isinstance(raw_targets, list):
        raise ValueError("LLM skill plan requires a 'target_skills' list")

    normalized: list[dict[str, Any]] = []
    for target in raw_targets:
        if isinstance(target, str):
            skill = target.strip()
            resume_label = skill
            reason = ""
            category = "technical"
        elif isinstance(target, dict):
            raw_skill = target.get("skill")
            raw_resume_label = target.get("resume_label", raw_skill)
            raw_reason = target.get("reason", "")
            raw_evidence_paths = target.get("evidence_paths", [])
            raw_evidence_bullet = target.get("evidence_bullet", "")
            raw_category = target.get("category", "technical")
            if (
                not isinstance(raw_skill, str)
                or not isinstance(raw_resume_label, str)
                or not isinstance(raw_reason, str)
                or not isinstance(raw_evidence_paths, list)
                or any(not isinstance(path, str) for path in raw_evidence_paths)
                or not isinstance(raw_evidence_bullet, str)
                or raw_category not in {"technical", "soft"}
            ):
                raise ValueError(
                    "Skill targets require text skill, resume_label and reason fields"
                )
            skill = raw_skill.strip()
            resume_label = raw_resume_label.strip()
            reason = raw_reason.strip()
            category = raw_category
            evidence_paths = [
                path.strip() for path in raw_evidence_paths if path.strip()
            ]
            evidence_bullet = raw_evidence_bullet.strip()
        else:
            raise ValueError("Skill targets must be strings or objects")
        if isinstance(target, str):
            evidence_paths = []
            evidence_bullet = ""
        if not skill:
            raise ValueError("Skill targets cannot be blank")
        normalized.append(
            {
                "skill": skill,
                "resume_label": resume_label or skill,
                "category": category,
                "reason": reason,
                "evidence_paths": evidence_paths,
                "evidence_bullet": evidence_bullet,
            }
        )

    raw_notes = result.get("strategy_notes", "")
    if not isinstance(raw_notes, str):
        raise ValueError("Skill plan strategy_notes must be text")

    return {
        **result,
        "target_skills": normalized,
        "strategy_notes": raw_notes.strip(),
    }


def _validate_resume_result(result: dict[str, Any]) -> dict[str, Any]:
    """Validate schema and reject a structurally valid but empty resume."""
    validated = ResumeData.model_validate(result).model_dump()
    if not has_meaningful_resume_content(validated):
        raise ValueError("LLM returned an empty structured resume")
    return validated


@dataclass(frozen=True)
class DiffConfidence:
    added: str
    removed: str
    modified: str


def _sanitize_user_input(text: str) -> str:
    """LLM-011: Sanitize user input to prevent prompt injection.

    Removes or redacts common injection patterns that could manipulate LLM behavior.
    """
    sanitized = text
    for pattern in _INJECTION_PATTERNS:
        sanitized = re.sub(pattern, "[REDACTED]", sanitized, flags=re.IGNORECASE)
    return sanitized


# ---------------------------------------------------------------------------
# Diff-based improvement: path resolution, applier, verifier, LLM generator
# ---------------------------------------------------------------------------

_PATH_SEGMENT_RE = re.compile(r"([a-zA-Z_]+)(?:\[(\d+)\])?")

# Allowed path patterns — only these can be modified by diffs
_ALLOWED_PATH_PATTERNS = [
    re.compile(r"^summary$"),
    re.compile(r"^workExperience\[\d+\]\.title$"),
    re.compile(r"^workExperience\[\d+\]\.description(\[\d+\])?$"),
    re.compile(r"^personalProjects\[\d+\]\.description(\[\d+\])?$"),
    # Education description is a single string (Education.description: str | None),
    # so only the scalar path is allowed — not a [j]-indexed bullet form.
    re.compile(r"^education\[\d+\]\.description$"),
    re.compile(r"^additional\.technicalSkills$"),
    re.compile(r"^additional\.languages$"),
    re.compile(r"^additional\.certificationsTraining$"),
    re.compile(r"^additional\.awards$"),
]

# Blocked path prefixes — always rejected
_BLOCKED_PATH_PREFIXES = frozenset(
    {
        "personalInfo",
        "customSections",
        "sectionMeta",
    }
)

# Blocked field names — rejected when they appear as the leaf of a path
_BLOCKED_FIELD_NAMES = frozenset(
    {
        "years",
        "company",
        "institution",
        "title",
        "degree",
        "name",
        "role",
        "github",
        "website",
        "location",
        "id",
    }
)

# Starting only where a digit run starts keeps a long unsuffixed run linear.
_METRIC_RE = re.compile(r"(?<!\d)\d+[%x]|\$\d+")


def _is_path_allowed(path: str) -> bool:
    """Check if a path is in the allowed whitelist."""
    return any(p.match(path) for p in _ALLOWED_PATH_PATTERNS)


def _is_path_blocked(path: str) -> bool:
    """Check if a path matches any blocked pattern."""
    if re.fullmatch(r"workExperience\[\d+\]\.title", path):
        return False
    for prefix in _BLOCKED_PATH_PREFIXES:
        if (
            path == prefix
            or path.startswith(prefix + ".")
            or path.startswith(prefix + "[")
        ):
            return True

    # Check if the leaf field is blocked
    segments = path.split(".")
    if segments:
        last_segment = segments[-1]
        field_name = re.sub(r"\[\d+\]$", "", last_segment)
        # "description" is the one allowed field that shares a name pattern
        if field_name in _BLOCKED_FIELD_NAMES and field_name != "description":
            return True

    if path.startswith("education"):
        # Education descriptions may be tailored; degree/institution/years stay
        # blocked (they are also caught by the blocked-leaf-name check above).
        if re.match(r"^education\[\d+\]\.description$", path):
            return False
        return True

    return False


def _resolve_path(data: dict[str, Any], path: str) -> tuple[Any, bool]:
    """Resolve a dot+bracket path to a value in the data dict.

    Returns:
        (value, success). On failure returns (None, False).
    """
    current: Any = data
    for segment_match in _PATH_SEGMENT_RE.finditer(path):
        key = segment_match.group(1)
        index_str = segment_match.group(2)

        if not isinstance(current, dict) or key not in current:
            return None, False
        current = current[key]

        if index_str is not None:
            index = int(index_str)
            if not isinstance(current, list) or index < 0 or index >= len(current):
                return None, False
            current = current[index]

    return current, True


def _set_at_path(data: dict[str, Any], path: str, value: Any) -> bool:
    """Set a value at the given path. Returns True on success."""
    segments = list(_PATH_SEGMENT_RE.finditer(path))
    if not segments:
        return False

    # Navigate to parent of the target
    current: Any = data
    for seg in segments[:-1]:
        key = seg.group(1)
        index_str = seg.group(2)

        if not isinstance(current, dict) or key not in current:
            return False
        current = current[key]

        if index_str is not None:
            index = int(index_str)
            if not isinstance(current, list) or index < 0 or index >= len(current):
                return False
            current = current[index]

    # Set on the final segment
    last = segments[-1]
    key = last.group(1)
    index_str = last.group(2)

    if index_str is not None:
        if not isinstance(current, dict) or key not in current:
            return False
        target = current[key]
        index = int(index_str)
        if not isinstance(target, list) or index < 0 or index >= len(target):
            return False
        target[index] = value
    else:
        if not isinstance(current, dict):
            return False
        current[key] = value

    return True


def _verify_original_matches(actual: Any, expected: str | list[str] | None) -> bool:
    """Verify that the original text from the diff matches the actual value.

    A replace must quote what it replaces: without ``original`` there is
    nothing to verify, so the change is rejected rather than applied blind.
    """
    if not isinstance(expected, str):
        return False  # a non-str original on a text action is malformed — reject
    if not isinstance(actual, str):
        return False
    return actual.strip().casefold() == expected.strip().casefold()


def is_fixed_row_append(
    change: ResumeChange, fixed_row_sections: tuple[str, ...]
) -> bool:
    """Whether ``change`` appends a row to a section whose bullet set is fixed."""
    section = change.path.split("[", 1)[0]
    return change.action == "append" and section in fixed_row_sections


_BULLET_LIST_PATH_RE = re.compile(
    r"^(?:workExperience|personalProjects)\[\d+\]\.description$"
)


def _description_row_sort_key(path: str) -> tuple[str, int, int]:
    match = re.fullmatch(
        r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
        path,
    )
    if not match:
        return ("", -1, -1)
    return (match.group(1), int(match.group(2)), int(match.group(3)))


def _bullet_order(source_rows: list[Any], proposed: list[Any]) -> list[int] | None:
    """Indices of ``source_rows`` in the order of ``proposed``, or None.

    ``proposed`` must be an exact permutation of the source bullets (compared
    case-insensitively); anything else is not a pure reorder.
    """
    if len(proposed) != len(source_rows) or not all(
        isinstance(item, str) for item in proposed
    ):
        return None
    remaining: dict[str, list[int]] = {}
    for index, row in enumerate(source_rows):
        if not isinstance(row, str):
            return None
        remaining.setdefault(row.strip().casefold(), []).append(index)
    order: list[int] = []
    for item in proposed:
        bucket = remaining.get(item.strip().casefold())
        if not bucket:
            return None
        order.append(bucket.pop(0))
    return order


def _apply_bullet_order(result: dict[str, Any], path: str, order: list[int]) -> bool:
    entry_path = path.rsplit(".", 1)[0]
    entry, resolved = _resolve_path(result, entry_path)
    if not resolved or not isinstance(entry, dict):
        return False
    rows = entry.get("description")
    if not isinstance(rows, list) or len(rows) != len(order):
        return False
    entry["description"] = [rows[i] for i in order]
    styles = entry.get("descriptionStyles")
    if isinstance(styles, list) and len(styles) == len(order):
        entry["descriptionStyles"] = [styles[i] for i in order]
    return True


def _condense_bullets(
    result: dict[str, Any],
    path: str,
    condensed_rows: list[str],
) -> bool:
    """Replace an entry's bullet list with a shorter version, keeping styles aligned."""
    entry_path = path.rsplit(".", 1)[0]
    entry, resolved = _resolve_path(result, entry_path)
    if not resolved or not isinstance(entry, dict):
        return False
    entry["description"] = condensed_rows
    styles = entry.get("descriptionStyles")
    if isinstance(styles, list):
        first_style = next(
            (style for style in styles if isinstance(style, str)), "bullet"
        )
        entry["descriptionStyles"] = [first_style] * len(condensed_rows)
    return True


def apply_diffs(
    original: dict[str, Any],
    changes: list[ResumeChange],
    allowed_skill_targets: list[dict[str, Any] | str] | None = None,
    *,
    fixed_row_sections: tuple[str, ...] = (),
    allow_bullet_reorder: bool = False,
    allow_work_title_rewrite: bool = False,
    allow_bullet_split: bool = False,
    require_skill_evidence: bool = False,
) -> tuple[dict[str, Any], list[ResumeChange], list[ResumeChange]]:
    """Apply verified diffs to original resume.

    Each change goes through 4 gates:
    1. Path is in allowed whitelist
    2. Path is not in blocked list
    3. Path resolves to an actual value in the original
    4. Original text matches (for replace actions)

    For reorder: validates the new list contains exactly the same items.

    Args:
        original: The original resume data (ResumeData-compatible dict)
        changes: List of changes from the LLM
        allowed_skill_targets: Verified skill targets allowed for add_skill actions
        fixed_row_sections: Sections whose bullet set the harness already chose;
            appends to them are rejected so rewriting never adds bullets
        allow_bullet_reorder: Whether a "reorder" of a work or project entry's
            bullets is allowed (heavy rewrite). It names the original bullets in
            their new order and is applied after every other change, so replaces
            keep addressing the original indices.

    Returns:
        (result_dict, applied_changes, rejected_changes)
    """
    result = copy.deepcopy(original)
    applied: list[ResumeChange] = []
    rejected: list[ResumeChange] = []
    allowed_skill_keys = _build_allowed_skill_target_keys(allowed_skill_targets)
    if require_skill_evidence:
        allowed_skill_keys &= _skill_targets_with_rewritten_evidence(
            changes, allowed_skill_targets or [], fixed_row_sections, original
        )
    bullet_orders: list[tuple[ResumeChange, list[int]]] = []

    ordered_changes = changes
    if allow_bullet_split:
        # Splits insert rows, so process higher indices first and keep all
        # other diff paths anchored to the source resume.
        ordered_changes = sorted(
            changes,
            key=lambda change: _description_row_sort_key(change.path),
            reverse=True,
        )

    for change in ordered_changes:
        path = change.path
        action = change.action

        # Gate 1: Path must be in allowed whitelist
        if not _is_path_allowed(path):
            logger.info("Diff rejected (not in allowed list): %s", path)
            rejected.append(change)
            continue

        # Gate 2: Path must not be blocked
        if _is_path_blocked(path):
            logger.info("Diff rejected (blocked path): %s", path)
            rejected.append(change)
            continue

        if (
            re.fullmatch(r"workExperience\[\d+\]\.title", path)
            and not allow_work_title_rewrite
        ):
            logger.info("Diff rejected (title changes require heavy rewrite): %s", path)
            rejected.append(change)
            continue

        # Gate 3: Path must resolve to a real value
        actual_value, resolved = _resolve_path(result, path)
        if not resolved:
            logger.info("Diff rejected (path not found): %s", path)
            rejected.append(change)
            continue

        if action == "replace":
            # Gate 4: Original text must match what's actually there
            if not _verify_original_matches(actual_value, change.original):
                logger.info(
                    "Diff rejected (original mismatch): path=%s expected=%r actual=%r",
                    path,
                    change.original,
                    actual_value,
                )
                rejected.append(change)
                continue

            # Replace must use a string value (not list)
            if not isinstance(change.value, str):
                logger.info("Diff rejected (replace with non-string value): %s", path)
                rejected.append(change)
                continue

            if require_skill_evidence:
                allowed_terms = [
                    term
                    for target in (allowed_skill_targets or [])
                    if isinstance(target, dict)
                    for term in (target.get("skill"), target.get("resume_label"))
                    if isinstance(term, str) and term.strip()
                ]
                known_skills = skill_names(
                    original.get("additional", {}).get("technicalSkills", [])
                    if isinstance(original.get("additional"), dict)
                    else []
                )
                violations = fact_violations(
                    actual_value,
                    change.value,
                    known_terms=[*known_skills, *allowed_terms],
                    allowed_additions=allowed_terms,
                )
                if violations:
                    logger.info(
                        "Diff rejected (new or dropped claim): path=%s violations=%s",
                        path,
                        violations,
                    )
                    rejected.append(change)
                    continue

            if not _set_at_path(result, path, change.value):
                rejected.append(change)
                continue
            applied.append(change)

        elif action == "split":
            match = re.fullmatch(
                r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
                path,
            )
            split_rows = change.value
            if (
                not allow_bullet_split
                or not match
                or not isinstance(actual_value, str)
                or not _verify_original_matches(actual_value, change.original)
                or not isinstance(split_rows, list)
                or not 2 <= len(split_rows) <= 3
                or not all(isinstance(row, str) and row.strip() for row in split_rows)
            ):
                logger.info("Diff rejected (invalid bullet split): %s", path)
                rejected.append(change)
                continue

            section, entry_index, row_index = match.groups()
            entry = result[section][int(entry_index)]
            entry["description"][int(row_index) : int(row_index) + 1] = split_rows
            styles = entry.get("descriptionStyles")
            if isinstance(styles, list) and int(row_index) < len(styles):
                style = styles[int(row_index)]
                styles[int(row_index) : int(row_index) + 1] = [style] * len(split_rows)
            applied.append(change)

        elif action == "append":
            if is_fixed_row_append(change, fixed_row_sections):
                logger.info("Diff rejected (append to a fixed bullet set): %s", path)
                rejected.append(change)
                continue
            if not isinstance(actual_value, list):
                logger.info("Diff rejected (append to non-list): %s", path)
                rejected.append(change)
                continue
            # Append must use a non-empty string (not list, to avoid nested lists)
            if not isinstance(change.value, str) or not change.value.strip():
                logger.info(
                    "Diff rejected (append non-string or empty value): %s", path
                )
                rejected.append(change)
                continue
            actual_value.append(change.value)
            applied.append(change)

        elif action == "reorder" and _BULLET_LIST_PATH_RE.match(path):
            source_rows, _ = _resolve_path(original, path)
            order = (
                _bullet_order(source_rows, change.value)
                if allow_bullet_reorder
                and isinstance(source_rows, list)
                and isinstance(change.value, list)
                else None
            )
            if order is None or any(queued.path == path for queued, _ in bullet_orders):
                logger.info("Diff rejected (bullet reorder): %s", path)
                rejected.append(change)
                continue
            bullet_orders.append((change, order))

        elif action == "condense":
            source_rows, _ = _resolve_path(original, path)
            condensed_rows = change.value
            source_entry, entry_resolved = _resolve_path(
                original, path.rsplit(".", 1)[0]
            )
            source_styles = (
                source_entry.get("descriptionStyles", [])
                if entry_resolved and isinstance(source_entry, dict)
                else []
            )
            styles_allow_condense = not (
                isinstance(source_styles, list) and "plain" in source_styles
            )
            original_matches = (
                isinstance(change.original, list)
                and all(isinstance(row, str) for row in change.original)
                and isinstance(source_rows, list)
                and all(isinstance(row, str) for row in source_rows)
                and len(change.original) == len(source_rows)
                and all(
                    before.strip().casefold() == after.strip().casefold()
                    for before, after in zip(change.original, source_rows)
                    if isinstance(before, str) and isinstance(after, str)
                )
            )
            if (
                not allow_bullet_reorder
                or not _BULLET_LIST_PATH_RE.match(path)
                or not styles_allow_condense
                or not original_matches
                or not isinstance(condensed_rows, list)
                or not all(
                    isinstance(row, str) and row.strip() for row in condensed_rows
                )
                or len(condensed_rows) < 1
                or len(condensed_rows) >= len(source_rows)
            ):
                logger.info("Diff rejected (invalid bullet condensation): %s", path)
                rejected.append(change)
                continue

            allowed_terms = [
                term
                for target in (allowed_skill_targets or [])
                if isinstance(target, dict)
                for term in (target.get("skill"), target.get("resume_label"))
                if isinstance(term, str) and term.strip()
            ]
            violations = fact_violations(
                "\n".join(source_rows),
                "\n".join(condensed_rows),
                known_terms=allowed_terms,
                allowed_additions=allowed_terms,
            )
            if violations:
                logger.info(
                    "Diff rejected (condensed bullets dropped or added facts): "
                    "path=%s violations=%s",
                    path,
                    violations,
                )
                rejected.append(change)
                continue
            if not _condense_bullets(result, path, condensed_rows):
                rejected.append(change)
                continue
            applied.append(change)

        elif action == "reorder":
            if not isinstance(actual_value, list) or not isinstance(change.value, list):
                rejected.append(change)
                continue
            if path == "additional.technicalSkills" and has_skill_row_layout(
                actual_value
            ):
                # The user laid the skills out in rows ("---" breaks or bare
                # "Label:" lines); a relevance reorder would move skills between
                # rows. Keep the order and only add verified new skills after it.
                existing = skill_names(actual_value)
                added: list[str] = []
                for item in change.value:
                    skill = item.strip() if isinstance(item, str) else ""
                    if (
                        skill
                        and skill.casefold() not in existing
                        and normalize_skill_key(skill) in allowed_skill_keys
                    ):
                        added.append(skill)
                        existing.add(skill.casefold())
                if not added:
                    logger.info("Diff rejected (skills keep their rows): %s", path)
                    rejected.append(change)
                    continue
                if skills_end_in_open_label(actual_value):
                    actual_value.append(SKILL_ROW_BREAK)
                actual_value.extend(added)
                applied.append(change)
                continue
            orig_set = sorted(s.casefold() for s in actual_value if isinstance(s, str))
            new_set = sorted(s.casefold() for s in change.value if isinstance(s, str))
            reordered: list[str] = []
            if orig_set == new_set:
                # Pure permutation: map the new order back to original casing.
                casefold_to_originals: dict[str, list[str]] = {}
                for item in actual_value:
                    if isinstance(item, str):
                        casefold_to_originals.setdefault(item.casefold(), []).append(
                            item
                        )
                for item in change.value:
                    if isinstance(item, str):
                        originals = casefold_to_originals.get(item.casefold(), [])
                        reordered.append(originals.pop(0) if originals else item)
            else:
                # Salvage (issue #736): the LLM folded new/removed items into a
                # reorder. Rather than dropping the whole change, apply the SAFE
                # subset *in the requested order*: walk the proposed list, placing
                # each existing item where the model put it (so prioritized JD
                # skills stay near the top) and — for the skills list only —
                # inserting new items that pass the SAME verified gate as
                # add_skill. Originals the model omitted are appended at the end
                # so a real item is never silently lost. Other lists
                # (languages/certs/awards) have no verifier, so new items are
                # dropped to avoid fabrication.
                casefold_to_originals: dict[str, list[str]] = {}
                for item in actual_value:
                    if isinstance(item, str):
                        casefold_to_originals.setdefault(item.casefold(), []).append(
                            item
                        )
                original_cfs = set(casefold_to_originals)
                is_skills = path == "additional.technicalSkills"
                added_new: set[str] = set()
                for item in change.value:
                    if not isinstance(item, str):
                        continue
                    cf = item.casefold()
                    if cf in original_cfs:
                        bucket = casefold_to_originals[cf]
                        if (
                            bucket
                        ):  # place original in requested position (dupes preserved)
                            reordered.append(bucket.pop(0))
                        # else: a duplicate of an already-placed original — skip
                    elif is_skills and cf not in added_new:
                        skill = item.strip()
                        if skill and normalize_skill_key(skill) in allowed_skill_keys:
                            reordered.append(
                                skill
                            )  # verified new skill, requested position
                            added_new.add(cf)
                        else:
                            logger.info(
                                "Reorder salvage dropped unverified skill: %s", skill
                            )
                    # else: non-skills new item → dropped (no verifier to ground it)
                for item in actual_value:  # append any originals the model omitted
                    if isinstance(item, str):
                        bucket = casefold_to_originals[item.casefold()]
                        if bucket:
                            reordered.append(bucket.pop(0))
                logger.info("Diff reorder salvaged (item-set mismatch): %s", path)
            if not _set_at_path(result, path, reordered):
                rejected.append(change)
                continue
            applied.append(change)

        elif action == "add_skill":
            if path != "additional.technicalSkills":
                logger.info("Diff rejected (add_skill outside skills): %s", path)
                rejected.append(change)
                continue
            if not isinstance(actual_value, list):
                logger.info("Diff rejected (add_skill to non-list): %s", path)
                rejected.append(change)
                continue
            if not isinstance(change.value, str) or not change.value.strip():
                logger.info("Diff rejected (add_skill empty/non-string): %s", path)
                rejected.append(change)
                continue
            new_skill = change.value.strip()
            # Count skills inside "Label: a, b" lines too, so a grouped skill
            # is not added a second time.
            if new_skill.casefold() in skill_names(actual_value):
                logger.info("Diff rejected (duplicate skill): %s", new_skill)
                rejected.append(change)
                continue
            if normalize_skill_key(new_skill) not in allowed_skill_keys:
                logger.info(
                    "Diff rejected (skill not in verified targets): %s", new_skill
                )
                rejected.append(change)
                continue
            if skills_end_in_open_label(actual_value):
                actual_value.append(SKILL_ROW_BREAK)
            actual_value.append(new_skill)
            applied.append(change)

        else:
            logger.info("Diff rejected (unknown action): %s", action)
            rejected.append(change)

    for change, order in bullet_orders:
        if _apply_bullet_order(result, change.path, order):
            applied.append(change)
        else:
            rejected.append(change)

    return result, applied, rejected


def _skill_targets_with_rewritten_evidence(
    changes: list[ResumeChange],
    skill_targets: list[dict[str, Any] | str],
    fixed_row_sections: tuple[str, ...] = (),
    existing_data: dict[str, Any] | None = None,
) -> set[str]:
    """Allow planned skills when mapped current or rewritten text proves them."""
    evidence_bullets: list[tuple[str, str, str]] = []
    for change in changes:
        if change.action == "condense" and isinstance(change.value, list):
            entry_path = change.path.rsplit(".description", 1)[0]
            evidence_bullets.extend(
                (entry_path, change.path, row)
                for row in change.value
                if isinstance(row, str) and row.strip()
            )
            continue
        if not isinstance(change.value, str) or not change.value.strip():
            continue
        if (
            change.action == "replace"
            and isinstance(change.original, str)
            and change.value.strip() != change.original.strip()
        ):
            if change.path == "summary":
                evidence_bullets.append(("summary", "summary", change.value))
            elif re.fullmatch(
                r"(?:workExperience|personalProjects)\[\d+\]\.description\[\d+\]",
                change.path,
            ):
                entry_path = change.path.split(".description[", maxsplit=1)[0]
                evidence_bullets.append((entry_path, change.path, change.value))
        elif change.action == "append" and re.fullmatch(
            r"(?:workExperience|personalProjects)\[\d+\]\.description",
            change.path,
        ):
            entry_path = change.path.removesuffix(".description")
            section = entry_path.split("[", maxsplit=1)[0]
            if section in fixed_row_sections:
                continue
            evidence_bullets.append((entry_path, change.path, change.value))
    supported: set[str] = set()
    for target in skill_targets:
        if not isinstance(target, dict):
            continue
        if target.get("category", "technical") == "soft":
            continue
        skill = str(target.get("skill", "")).strip()
        resume_label = str(target.get("resume_label", skill)).strip() or skill
        evidence_paths = target.get("evidence_paths", [])
        if not skill or not isinstance(evidence_paths, list):
            continue
        rewritten_support = any(
            isinstance(path, str)
            and any(
                (
                    path == "summary"
                    and bullet_path == "summary"
                    or path != "summary"
                    and entry_path == path.split(".description[", maxsplit=1)[0]
                    and (bullet_path == path or bullet_path.endswith(".description"))
                )
                and (
                    skill_phrase_matches(skill, bullet_text)
                    or skill_phrase_matches(resume_label, bullet_text)
                )
                for entry_path, bullet_path, bullet_text in evidence_bullets
            )
            for path in evidence_paths
        )
        existing_support = False
        if isinstance(existing_data, dict):
            for path in evidence_paths:
                if not isinstance(path, str):
                    continue
                if path != "summary" and not re.fullmatch(
                    r"(?:workExperience|personalProjects)\[\d+\]\.description\[\d+\]",
                    path,
                ):
                    continue
                text, resolved = _resolve_path(existing_data, path)
                if (
                    resolved
                    and isinstance(text, str)
                    and (
                        skill_phrase_matches(skill, text)
                        or skill_phrase_matches(resume_label, text)
                    )
                ):
                    existing_support = True
                    break
        if rewritten_support or existing_support:
            supported.add(normalize_skill_key(skill))
            supported.add(normalize_skill_key(resume_label))
    return supported


def complete_heavy_skill_evidence(
    data: dict[str, Any],
    skill_targets: list[dict[str, Any]],
    fixed_row_sections: tuple[str, ...] = (),
    condensed_entries: set[str] | None = None,
) -> tuple[dict[str, Any], list[ResumeChange], list[ResumeChange]]:
    """Synchronize approved skill evidence with the bullet/summary and skills list."""
    changes: list[ResumeChange] = []
    current_skills = skill_names(
        data.get("additional", {}).get("technicalSkills", [])
        if isinstance(data.get("additional"), dict)
        else []
    )
    for target in skill_targets:
        skill = str(target.get("skill", "")).strip()
        resume_label = str(target.get("resume_label", skill)).strip() or skill
        category = target.get("category", "technical")
        evidence_paths = target.get("evidence_paths", [])
        evidence_bullet = str(target.get("evidence_bullet", "")).strip()
        if not skill:
            continue
        evidence_bullet_is_valid = (
            category == "soft"
            or not evidence_bullet
            or (
                skill_phrase_matches(skill, evidence_bullet)
                or skill_phrase_matches(resume_label, evidence_bullet)
            )
        )
        if not isinstance(evidence_paths, list):
            continue
        if "summary" in evidence_paths:
            summary = data.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                continue
            summary_has_skill = skill_phrase_matches(
                skill, summary
            ) or skill_phrase_matches(resume_label, summary)
            if not summary_has_skill:
                continue
            is_language_target = bool(
                re.search(r"\b(?:language|język)\b", skill, re.IGNORECASE)
                and not re.search(
                    r"\b(?:programming|programowania)\b", skill, re.IGNORECASE
                )
            )
            if not is_language_target and not any(
                skill_phrase_matches(skill, existing)
                or skill_phrase_matches(resume_label, existing)
                for existing in current_skills
            ):
                changes.append(
                    ResumeChange(
                        path="additional.technicalSkills",
                        action="add_skill",
                        original=None,
                        value=resume_label,
                        reason=f"Supported by the tailored summary: {resume_label}",
                    )
                )
                current_skills.add(resume_label.casefold())
            continue

        match = next(
            (
                re.fullmatch(
                    r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
                    path,
                )
                for path in evidence_paths
                if isinstance(path, str)
                and re.fullmatch(
                    r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
                    path,
                )
            ),
            None,
        )
        if match is None:
            continue
        section, index, row_index = (
            match.group(1),
            int(match.group(2)),
            int(match.group(3)),
        )
        if section in fixed_row_sections:
            continue
        if f"{section}[{index}].description" in (condensed_entries or set()):
            continue
        entries = data.get(section, [])
        if not isinstance(entries, list) or index >= len(entries):
            continue
        entry = entries[index]
        rows = entry.get("description", []) if isinstance(entry, dict) else []
        if not isinstance(rows, list) or row_index >= len(rows):
            continue
        bullet_has_skill = any(
            isinstance(row, str)
            and (
                skill_phrase_matches(skill, row)
                or skill_phrase_matches(resume_label, row)
            )
            for row in rows
        )
        current_bullet = rows[row_index]
        if not bullet_has_skill and (
            not isinstance(current_bullet, str) or not current_bullet.strip()
        ):
            continue
        if not bullet_has_skill:
            if not evidence_bullet or not evidence_bullet_is_valid:
                # Never manufacture a dangling keyword suffix. Prefer the
                # already-tailored line when it proves the target; otherwise
                # omit a planner rewrite that does not actually name it.
                continue
            changes.append(
                ResumeChange(
                    path=f"{section}[{index}].description[{row_index}]",
                    action="replace",
                    original=current_bullet,
                    value=evidence_bullet,
                    reason=f"Naturally integrates {skill} into existing evidence",
                )
            )
        is_language_target = bool(
            re.search(r"\b(?:language|język)\b", skill, re.IGNORECASE)
            and not re.search(
                r"\b(?:programming|programowania)\b", skill, re.IGNORECASE
            )
        )
        if (
            category != "soft"
            and not is_language_target
            and not any(
                skill_phrase_matches(skill, existing)
                or skill_phrase_matches(resume_label, existing)
                for existing in current_skills
            )
        ):
            changes.append(
                ResumeChange(
                    path="additional.technicalSkills",
                    action="add_skill",
                    original=None,
                    value=resume_label,
                    reason=f"Supported by the mapped entry: {resume_label}",
                )
            )
            current_skills.add(resume_label.casefold())

    if not changes:
        return data, [], []
    result, applied, rejected = apply_diffs(
        original=data,
        changes=changes,
        allowed_skill_targets=skill_targets,
        fixed_row_sections=fixed_row_sections,
        require_skill_evidence=True,
    )
    logger.info(
        "Heavy evidence completion: %d bullets appended, %d skills added, %d rejected",
        sum(change.action == "append" for change in applied),
        sum(change.action == "add_skill" for change in applied),
        len(rejected),
    )
    return result, applied, rejected


def _count_description_words(data: dict[str, Any]) -> int:
    """Count total words in all description and summary fields."""
    total = 0
    for key in ("workExperience", "personalProjects"):
        for entry in data.get(key, []):
            if isinstance(entry, dict):
                desc = entry.get("description", [])
                if isinstance(desc, list):
                    total += sum(len(str(d).split()) for d in desc)
                elif isinstance(desc, str):
                    total += len(desc.split())
    summary = data.get("summary", "")
    if isinstance(summary, str):
        total += len(summary.split())
    return total


def verify_diff_result(
    original: dict[str, Any],
    result: dict[str, Any],
    applied_changes: list[ResumeChange],
    job_keywords: dict[str, Any],
    *,
    allow_work_title_rewrite: bool = False,
) -> list[str]:
    """Local quality checks on the diff result. Returns list of warnings.

    All checks are local (zero LLM cost). Warnings are informational —
    they don't block the response.
    """
    warnings: list[str] = []

    # Check 1: No empty result
    if not applied_changes:
        warnings.append("No changes were applied — resume returned unchanged")
        return warnings

    # Check 2: Section counts preserved
    for key, label in [
        ("workExperience", "work experience"),
        ("education", "education"),
        ("personalProjects", "project"),
    ]:
        orig_count = len(original.get(key, []))
        result_count = len(result.get(key, []))
        if orig_count != result_count:
            warnings.append(
                f"Section count changed: {label} ({orig_count} → {result_count})"
            )

    # Check 3: Identity fields unchanged
    work_identity_fields = ["company"]
    if not allow_work_title_rewrite:
        work_identity_fields.append("title")
    for key, id_fields in [
        ("workExperience", work_identity_fields),
        ("education", ["institution", "degree"]),
    ]:
        orig_entries = original.get(key, [])
        result_entries = result.get(key, [])
        for i, (orig, res) in enumerate(zip(orig_entries, result_entries)):
            if not isinstance(orig, dict) or not isinstance(res, dict):
                continue
            for field in id_fields:
                o_val = str(orig.get(field, "")).strip()
                r_val = str(res.get(field, "")).strip()
                if o_val and o_val != r_val:
                    warnings.append(
                        f"Identity field changed: {key}[{i}].{field} "
                        f"('{o_val}' → '{r_val}')"
                    )

    # Check 4: Word count ratio
    orig_words = _count_description_words(original)
    result_words = _count_description_words(result)
    if orig_words > 0 and result_words > orig_words * 1.8:
        warnings.append(
            f"Word count increased significantly: "
            f"{orig_words} → {result_words} ({result_words / orig_words:.1f}x)"
        )

    # Check 5: Invented metrics (covers both replace and append)
    for change in applied_changes:
        if change.action in ("replace", "append") and isinstance(change.value, str):
            new_metrics = set(_METRIC_RE.findall(change.value))
            # For append, original is None — any metric is potentially invented
            original_text = change.original or ""
            old_metrics = set(_METRIC_RE.findall(original_text))
            invented = new_metrics - old_metrics
            if invented:
                warnings.append(
                    f"Possible invented metric in {change.path}: "
                    f"{', '.join(invented)} (not in original)"
                )

    return warnings


async def generate_resume_diffs(
    original_resume: str,
    job_description: str,
    job_keywords: dict[str, Any],
    language: str = "en",
    prompt_id: str | None = None,
    original_resume_data: dict[str, Any] | None = None,
    skill_targets: list[dict[str, Any]] | None = None,
    *,
    fixed_row_sections: tuple[str, ...] = (),
    required_paths: list[str] | None = None,
) -> ImproveDiffResult:
    """Generate targeted resume diffs via LLM.

    Instead of asking the LLM for the full resume, asks for a list of
    targeted changes. Each change specifies a path, action, and new value.

    Args:
        original_resume: Resume content (markdown)
        job_description: Target job description
        job_keywords: Extracted job keywords
        language: Output language code (en, es, zh, ja)
        prompt_id: Strategy id (nudge/keywords/full)
        original_resume_data: Structured resume JSON
        skill_targets: Verified skill targets from the planning pass
        fixed_row_sections: Sections whose bullet set the harness already chose;
            the prompt tells the LLM not to append bullets to them

    Returns:
        ImproveDiffResult with list of changes and strategy notes
    """
    keywords_str = _prepare_keywords_for_prompt(job_keywords)
    output_language = get_language_name(language)

    # LLM-011: Sanitize job description before inserting it into either prompt.
    sanitized_jd = _sanitize_user_input(job_description)

    # Diff paths and apply_diffs both address structured ResumeData. Heavy mode
    # must therefore quote its originals from that same JSON, even when dates
    # have only year precision; Markdown normalization otherwise causes
    # original-mismatch rejections that the narrower completion pass cannot
    # reliably recover.
    if original_resume_data is not None:
        if prompt_id == "heavy" or _has_month_in_dates(original_resume_data):
            resume_input = json.dumps(original_resume_data, ensure_ascii=False)
        else:
            resume_input = original_resume
    else:
        resume_input = original_resume

    selected_id = prompt_id or DEFAULT_IMPROVE_PROMPT_ID
    if selected_id not in DIFF_STRATEGY_INSTRUCTIONS:
        logger.warning(
            "Unknown prompt_id '%s'; using default diff strategy.",
            selected_id,
        )
    if required_paths:
        prompt = DIFF_COMPLETION_PROMPT.format(
            output_language=output_language,
            required_paths=json.dumps(required_paths, ensure_ascii=False),
            job_keywords=keywords_str,
            skill_targets=_prepare_skill_targets_for_prompt(skill_targets),
            job_description=sanitized_jd,
            original_resume=resume_input,
        )

        def response_validator(result: dict[str, Any]) -> dict[str, Any]:
            return _validate_completion_diff_result(result, set(required_paths))

    else:
        strategy_instruction = DIFF_STRATEGY_INSTRUCTIONS.get(
            selected_id, DIFF_STRATEGY_INSTRUCTIONS[DEFAULT_IMPROVE_PROMPT_ID]
        )
        if selected_id == "heavy":
            strategy_instruction += (
                " Keep domain labels no more specific than the source evidence. "
                "Transferable customer service, staff training, internal software "
                "use, or team coordination does not establish a specialist domain "
                "claim on its own. Preserve the source domain unless the resume "
                "shows the target-domain work directly."
            )
        if fixed_row_sections:
            strategy_instruction += " " + DIFF_FIXED_ROWS_INSTRUCTION.format(
                sections=" and ".join(fixed_row_sections)
            )
        prompt = DIFF_IMPROVE_PROMPT.format(
            strategy_instruction=strategy_instruction,
            output_language=output_language,
            job_keywords=keywords_str,
            skill_targets=_prepare_skill_targets_for_prompt(skill_targets),
            job_description=sanitized_jd,
            original_resume=resume_input,
        )
        response_validator = _validate_diff_result

    config = get_llm_config()
    model_name = get_model_name(config)
    result = await complete_json(
        prompt=prompt,
        system_prompt="You are an expert resume editor. Output only valid JSON with targeted changes.",
        max_tokens=get_safe_max_tokens(model_name, config=config),
        schema_type="diff",
        response_validator=response_validator,
        operation_name="resume_diff_generation",
    )

    return ImproveDiffResult.model_validate(response_validator(result))


async def extract_job_keywords(job_description: str) -> dict[str, Any]:
    """Extract keywords and requirements from job description.

    Args:
        job_description: Raw job description text

    Returns:
        Structured keywords and requirements
    """
    # LLM-011: Sanitize job description before using in prompt
    sanitized_jd = _sanitize_user_input(job_description)
    prompt = EXTRACT_KEYWORDS_PROMPT.format(job_description=sanitized_jd)

    result = await complete_json(
        prompt=prompt,
        system_prompt="You are an expert job description analyzer.",
        schema_type="keywords",
        response_validator=_validate_keyword_result,
    )
    return _validate_keyword_result(result)


MONTH_PATTERN = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b",
    re.IGNORECASE,
)


def _has_month_in_dates(data: dict[str, Any]) -> bool:
    """Check whether any years field in the structured data includes a month."""
    for section_key in ("workExperience", "education", "personalProjects"):
        entries = data.get(section_key, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict):
                years = entry.get("years", "")
                if isinstance(years, str) and MONTH_PATTERN.search(years):
                    return True
    custom_sections = data.get("customSections", {})
    if isinstance(custom_sections, dict):
        for section in custom_sections.values():
            if isinstance(section, dict) and section.get("sectionType") == "itemList":
                items = section.get("items", [])
                if not isinstance(items, list):
                    continue
                for item in items:
                    if isinstance(item, dict):
                        years = item.get("years", "")
                        if isinstance(years, str) and MONTH_PATTERN.search(years):
                            return True
    return False


def _prepare_keywords_for_prompt(job_keywords: dict[str, Any]) -> str:
    """Format job keywords as a focused, readable list for the LLM prompt.

    Includes skills, responsibilities, and keywords; drops informational fields
    that add noise without helping the LLM tailor.
    """
    sections: list[str] = []

    required = job_keywords.get("required_skills", [])
    if required:
        sections.append(
            "Required skills to emphasize:\n- " + "\n- ".join(str(s) for s in required)
        )

    preferred = job_keywords.get("preferred_skills", [])
    if preferred:
        sections.append(
            "Preferred skills (include only if resume supports them):\n- "
            + "\n- ".join(str(s) for s in preferred)
        )

    responsibilities = job_keywords.get("key_responsibilities", [])
    if responsibilities:
        sections.append(
            "Core responsibilities to align where resume evidence supports them:\n- "
            + "\n- ".join(str(item) for item in responsibilities)
        )

    keywords = job_keywords.get("keywords", [])
    if keywords:
        sections.append(
            "Additional keywords to weave in naturally:\n- "
            + "\n- ".join(str(k) for k in keywords)
        )

    return "\n\n".join(sections) if sections else "No specific keywords extracted."


def _extract_skill_index(items: Any) -> dict[str, str]:
    """Build a normalized skill index from a string list."""
    if not isinstance(items, list):
        return {}
    index: dict[str, str] = {}
    for item in items:
        if not isinstance(item, str):
            continue
        skill = item.strip()
        if skill:
            index.setdefault(normalize_skill_key(skill), skill)
    return index


def _build_allowed_skill_target_keys(
    allowed_skill_targets: list[dict[str, Any] | str] | None,
) -> set[str]:
    """Build normalized keys for skills approved by the planning verifier."""
    keys: set[str] = set()
    for target in allowed_skill_targets or []:
        if isinstance(target, str):
            skills = (target,)
        elif isinstance(target, dict):
            skills = (
                str(target.get("skill", "")),
                str(target.get("resume_label", "")),
            )
        else:
            continue
        keys.update(normalize_skill_key(skill) for skill in skills if skill.strip())
    return keys


def _extract_jd_skill_index(
    job_keywords: dict[str, Any],
    job_description: str | None = None,
    *,
    include_all_keywords: bool = False,
) -> dict[str, str]:
    """Build a normalized index of explicit JD skills and their atomic terms."""
    index: dict[str, str] = {}
    skill_phrases: list[str] = []
    for field in ("required_skills", "preferred_skills"):
        values = job_keywords.get(field, [])
        if not isinstance(values, list):
            continue
        for value in values:
            if not isinstance(value, str):
                continue
            skill = value.strip()
            if skill and (
                job_description is None or keyword_in_text(skill, job_description)
            ):
                index.setdefault(normalize_skill_key(skill), skill)
                skill_phrases.append(skill)

    # Keyword extraction sometimes represents real skills as parts of grouped
    # requirements, e.g. "Bash or Python" or "Zabbix and other monitoring tools".
    # Permit those atomic JD terms as targets, while keeping unrelated keywords
    # (e.g. CI/CD mentioned only elsewhere) outside the skill allowlist.
    keywords = job_keywords.get("keywords", [])
    if isinstance(keywords, list):
        for value in keywords:
            if not isinstance(value, str) or not value.strip():
                continue
            keyword = value.strip()
            if include_all_keywords and (
                job_description is None or keyword_in_text(keyword, job_description)
            ):
                index.setdefault(normalize_skill_key(keyword), keyword)
            elif any(keyword_in_text(keyword, phrase) for phrase in skill_phrases):
                index.setdefault(normalize_skill_key(keyword), keyword)
    return index


def _skill_present_in_resume_text(skill: str, resume_data: dict[str, Any]) -> bool:
    """Return True when a skill phrase already appears in the resume text."""
    text = json.dumps(resume_data, ensure_ascii=False)
    return skill_phrase_matches(skill, text)


def verify_skill_target_plan(
    raw_plan: dict[str, Any],
    original_resume_data: dict[str, Any],
    job_keywords: dict[str, Any],
    job_description: str | None = None,
    require_experience_evidence: bool = False,
) -> dict[str, Any]:
    """Filter and classify LLM-proposed skill targets before diff generation.

    Existing resume skills are accepted as low-risk targets. In heavy mode,
    new JD skills require a valid mapped bullet or summary as evidence.
    Other strategies retain their previous JD-target behavior.
    """
    original_skills = _extract_skill_index(
        original_resume_data.get("additional", {}).get("technicalSkills", [])
    )
    jd_skills = _extract_jd_skill_index(
        job_keywords,
        job_description,
        include_all_keywords=require_experience_evidence,
    )
    raw_targets = raw_plan.get("target_skills", [])
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()

    if not isinstance(raw_targets, list):
        raw_targets = []

    for target in raw_targets:
        if isinstance(target, str):
            skill = target.strip()
            resume_label = skill
            reason = ""
            evidence_paths: list[str] = []
            evidence_bullet = ""
            category = "technical"
        elif isinstance(target, dict):
            skill = str(target.get("skill", "")).strip()
            resume_label = str(target.get("resume_label", skill)).strip() or skill
            reason = str(target.get("reason", "")).strip()
            evidence_bullet = str(target.get("evidence_bullet", "")).strip()
            category = (
                target.get("category", "technical")
                if target.get("category", "technical") in {"technical", "soft"}
                else "technical"
            )
            raw_evidence_paths = target.get("evidence_paths", [])
            evidence_paths = (
                [path for path in raw_evidence_paths if isinstance(path, str)]
                if isinstance(raw_evidence_paths, list)
                else []
            )
        else:
            continue

        # If the planner returned the localized label in both fields, recover
        # the exact JD target through the bilingual equivalence map.
        if normalize_skill_key(skill) not in jd_skills:
            canonical_jd_skill = next(
                (
                    phrase
                    for phrase in jd_skills.values()
                    if skill_phrase_matches(phrase, skill)
                ),
                None,
            )
            if canonical_jd_skill:
                skill = canonical_jd_skill

        # Language proficiency is verified and scored from additional.languages;
        # it should not be rewritten into experience or duplicated as a skill.
        is_language_target = bool(
            re.search(r"\b(?:language|język)\b", skill, re.IGNORECASE)
            and not re.search(
                r"\b(?:programming|programowania)\b", skill, re.IGNORECASE
            )
        )
        if is_language_target:
            continue

        skill_key = normalize_skill_key(skill)
        if not skill or skill_key in seen:
            continue
        seen.add(skill_key)

        verified_evidence_paths: list[str] = []
        for path in evidence_paths:
            if path == "summary":
                summary = original_resume_data.get("summary")
                if isinstance(summary, str) and summary.strip():
                    verified_evidence_paths.append(path)
                continue
            if not re.fullmatch(
                r"(?:workExperience|personalProjects)\[\d+\]\.description\[\d+\]",
                path,
            ):
                continue
            evidence, resolved = _resolve_path(original_resume_data, path)
            if resolved and isinstance(evidence, str) and evidence.strip():
                verified_evidence_paths.append(path)

        existing_skill = original_skills.get(skill_key) or next(
            (
                value
                for value in original_skills.values()
                if skill_phrase_matches(skill, value)
            ),
            None,
        )
        if existing_skill:
            accepted.append(
                {
                    "skill": skill,
                    "resume_label": existing_skill,
                    "category": category,
                    "source": "existing",
                    "reason": reason or "Already present in resume skills",
                    "evidence_paths": verified_evidence_paths,
                    "evidence_bullet": evidence_bullet,
                }
            )
        elif skill_key in jd_skills:
            if require_experience_evidence and not verified_evidence_paths:
                rejected.append(
                    {
                        "skill": jd_skills[skill_key],
                        "resume_label": resume_label,
                        "source": "unsupported_by_experience",
                        "reason": (
                            "No valid source evidence path was supplied for this "
                            "required or preferred skill"
                        ),
                    }
                )
                continue
            accepted.append(
                {
                    "skill": jd_skills[skill_key],
                    "resume_label": resume_label,
                    "category": category,
                    "source": (
                        "jd_added_with_experience_evidence"
                        if require_experience_evidence
                        else "jd_added"
                    ),
                    "reason": reason or "Required or preferred by the job description",
                    "evidence_paths": verified_evidence_paths,
                    "evidence_bullet": evidence_bullet,
                }
            )
        elif require_experience_evidence and verified_evidence_paths:
            # In heavy mode the planner is deliberately allowed to infer a
            # contextual synonym/tool beyond the ATS extractor's vocabulary.
            # The verified source path is the guard; the user authorized
            # reasonable domain inference for this rewrite.
            accepted.append(
                {
                    "skill": skill,
                    "resume_label": resume_label,
                    "category": category,
                    "source": "contextual_inference",
                    "reason": reason or "Plausibly inferred from the mapped entry",
                    "evidence_paths": verified_evidence_paths,
                    "evidence_bullet": evidence_bullet,
                }
            )
        elif _skill_present_in_resume_text(skill, original_resume_data):
            accepted.append(
                {
                    "skill": skill,
                    "resume_label": resume_label,
                    "category": category,
                    "source": "supported_by_resume",
                    "reason": reason or "Appears in the existing resume content",
                    "evidence_paths": verified_evidence_paths,
                    "evidence_bullet": evidence_bullet,
                }
            )
        else:
            rejected.append(
                {
                    "skill": skill,
                    "resume_label": resume_label,
                    "category": category,
                    "source": "unsupported",
                    "reason": reason or "Not found in resume or job keywords",
                }
            )

    return {
        "accepted": accepted,
        "rejected": rejected,
        "strategy_notes": str(raw_plan.get("strategy_notes", "")),
    }


async def generate_skill_target_plan(
    original_resume_data: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str = "en",
) -> dict[str, Any]:
    """Ask the LLM for a compact skill target plan before editing diffs."""
    output_language = get_language_name(language)
    existing_skills = original_resume_data.get("additional", {}).get(
        "technicalSkills", []
    )
    sanitized_jd = _sanitize_user_input(job_description)
    prompt = SKILL_TARGET_PLAN_PROMPT.format(
        output_language=output_language,
        inference_policy=(
            "The candidate authorizes practical inference for skills requested in the JD. "
            "Use only skills in required_skills, preferred_skills, or JD keywords; map each "
            "to an existing non-empty work/project bullet whose duties or project context "
            "support it. A common tool is a hypothesis, not proof: phrase it as basic or "
            "practical exposure unless the source supports more. Never infer a skill solely "
            "from an employer name or broad industry label."
        ),
        contextual_hints=json.dumps(
            _contextual_skill_hints(original_resume_data, job_keywords),
            ensure_ascii=False,
        ),
        existing_skills=json.dumps(existing_skills, ensure_ascii=False),
        job_keywords=_prepare_keywords_for_prompt(job_keywords),
        job_description=sanitized_jd,
        original_resume=json.dumps(original_resume_data, ensure_ascii=False),
    )

    config = get_llm_config()
    model_name = get_model_name(config)
    result = await complete_json(
        prompt=prompt,
        system_prompt=(
            "You are a resume skill planning agent. Output only valid JSON with "
            "target_skills and strategy_notes."
        ),
        # A skill plan contains evidence paths and sometimes full rewritten
        # bullets. 2048 tokens could truncate this valid, intentionally
        # detailed JSON response on a resume with several relevant skills.
        max_tokens=get_safe_max_tokens(model_name, requested=4096, config=config),
        schema_type="skill_plan",
        response_validator=_validate_skill_plan_result,
        operation_name="skill_target_planning",
    )
    return _validate_skill_plan_result(result)


def _prepare_skill_targets_for_prompt(
    skill_targets: list[dict[str, Any]] | None,
) -> str:
    """Format verified skill targets for the diff prompt."""
    if not skill_targets:
        return "No verified skill targets."
    lines: list[str] = []
    for target in skill_targets:
        skill = str(target.get("skill", "")).strip()
        if not skill:
            continue
        source = str(target.get("source", "unknown")).strip() or "unknown"
        category = str(target.get("category", "technical")).strip() or "technical"
        reason = str(target.get("reason", "")).strip()
        suffix = f": {reason}" if reason else ""
        evidence_paths = target.get("evidence_paths", [])
        evidence = (
            "; evidence bullet: " + ", ".join(evidence_paths)
            if isinstance(evidence_paths, list) and evidence_paths
            else ""
        )
        proof = str(target.get("evidence_bullet", "")).strip()
        planned_bullet = f"; planned proof bullet: {proof}" if proof else ""
        resume_label = str(target.get("resume_label", skill)).strip() or skill
        label = (
            f'; resume label: "{resume_label}"'
            if normalize_skill_key(resume_label) != normalize_skill_key(skill)
            else ""
        )
        lines.append(
            f"- {skill}{label} [{category}] ({source}){suffix}{evidence}{planned_bullet}"
        )
    return "\n".join(lines) if lines else "No verified skill targets."


def _contextual_skill_hints(
    resume_data: dict[str, Any], job_keywords: dict[str, Any]
) -> list[dict[str, str]]:
    """Suggest JD skills whose practical use is supported by a concrete entry."""
    requested = [
        value
        for field in ("required_skills", "preferred_skills", "keywords")
        for value in (job_keywords.get(field) or [])
        if isinstance(value, str) and value.strip()
    ]
    contexts = {
        "office/admin/reporting": (
            "office",
            "administr",
            "schedule",
            "coordinat",
            "report",
            "document",
            "budget",
            "event",
            "biur",
            "administrac",
            "harmonogram",
            "koordyn",
            "raport",
            "dokument",
            "budzet",
            "zestawien",
            "arkusz",
            "ewidencj",
            "wprowadzanie danych",
            "obieg dokument",
        ),
        "website/design": (
            "website",
            "web site",
            "landing page",
            "ui",
            "ux",
            "design",
            "prototype",
            "figma",
            "frontend",
            "front-end",
            "stron internetow",
            "strony internetow",
            "witryn",
            "projekt interfejs",
            "projektowanie interfejs",
            "makiet",
        ),
        "IT/systems/infrastructure": (
            "technical support",
            "system administr",
            "system operacyj",
            "server",
            "network",
            "linux",
            "cybersecurity",
            "devops",
            "infrastructure",
            "command line",
            "troubleshoot",
            "administracja system",
            "administrowan",
            "serwer",
            "konfiguracj sieci",
            "infrastruktur",
            "linux",
            "wiersz polecen",
            "technical support",
        ),
        "data/reporting": (
            "report",
            "analysis of data",
            "data analysis",
            "dashboard",
            "spreadsheet",
            "excel",
            "sql",
            "power query",
            "power bi",
            "raport",
            "zestawien",
            "arkusz",
            "excel",
            "analiza danych",
            "analizę danych",
            "praca na zbiorach danych",
            "zbiory danych",
        ),
        "data transformation": (
            "power query",
            "data transformation",
            "data cleansing",
            "data cleaning",
            "etl",
            "przeksztalcanie danych",
            "czyszczenie danych",
            "laczenie zbiorow danych",
        ),
        "bi/dashboard": (
            "power bi",
            "dashboard",
            "data visualization",
            "kpi dashboard",
            "pulpit menedzerski",
            "wizualizacja danych",
            "kokpit zarzadc",
        ),
        "database/query": (
            "sql",
            "database query",
            "relational database",
            "baza danych",
            "baz danych",
            "zapytania sql",
        ),
        "automation": (
            "automation",
            "automate",
            "workflow",
            "ai tool",
            "artificial intelligence",
            "process improvement",
            "automatyzac",
            "automatyz",
            "usprawnianie proces",
            "obieg dokument",
        ),
        "security/siem": (
            "cybersecurity",
            "security operations",
            "siem",
            "incident response",
            "security alert",
            "cyberbezpieczen",
            "bezpieczenstwo informatycz",
            "incydent bezpieczen",
            "alert bezpieczen",
            "soc ",
        ),
    }
    skill_context = {
        "microsoft office": ("office/admin/reporting",),
        "ms office": ("office/admin/reporting",),
        "excel": ("office/admin/reporting", "data/reporting"),
        "power query": ("data transformation",),
        "power bi": ("bi/dashboard",),
        "sql": ("database/query",),
        "figma": ("website/design",),
        "html": ("website/design",),
        "css": ("website/design",),
        "linux": ("IT/systems/infrastructure",),
        "networking": ("IT/systems/infrastructure",),
        "troubleshooting": ("IT/systems/infrastructure",),
        "elastic siem": ("security/siem",),
        "power automate": ("automation",),
        "ai agents": ("automation",),
        "automation": ("automation",),
    }
    hints: list[dict[str, str]] = []
    for section in ("workExperience", "personalProjects"):
        entries = resume_data.get(section)
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            description = entry.get("description", [])
            rows = description if isinstance(description, list) else [description]
            for row_index, row in enumerate(rows):
                if not isinstance(row, str) or not row.strip():
                    continue
                context = " ".join(
                    str(value)
                    for value in [entry.get("title", ""), entry.get("name", ""), row]
                ).casefold()
                categories = [
                    label
                    for label, terms in contexts.items()
                    if any(term in context for term in terms)
                ]
                if categories:
                    for skill in requested:
                        normalized = normalize_skill_key(skill)
                        relevant_categories = next(
                            (
                                labels
                                for term, labels in skill_context.items()
                                if term in normalized
                            ),
                            (),
                        )
                        supported = [
                            category
                            for category in categories
                            if category in relevant_categories
                        ]
                        if supported:
                            hints.append(
                                {
                                    "skill": skill,
                                    "evidence_path": (
                                        f"{section}[{index}].description[{row_index}]"
                                    ),
                                    "context": ", ".join(supported),
                                }
                            )
    deduplicated: dict[tuple[str, str], dict[str, str]] = {}
    for hint in hints:
        key = (
            normalize_skill_key(hint["skill"]),
            hint["evidence_path"],
        )
        existing = deduplicated.get(key)
        if existing is None:
            deduplicated[key] = hint
            continue
        contexts_for_path = set(existing["context"].split(", "))
        contexts_for_path.update(hint["context"].split(", "))
        existing["context"] = ", ".join(sorted(contexts_for_path))
    return list(deduplicated.values())


async def improve_resume(
    original_resume: str,
    job_description: str,
    job_keywords: dict[str, Any],
    language: str = "en",
    prompt_id: str | None = None,
    original_resume_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Improve resume to better match job description.

    Args:
        original_resume: Original resume content (markdown)
        job_description: Target job description
        job_keywords: Extracted job keywords
        language: Output language code (en, es, zh, ja)
        prompt_id: Which tailor prompt to use
        original_resume_data: Structured resume JSON; used instead of
            markdown when available for higher-fidelity LLM input

    Returns:
        Improved resume data matching ResumeData schema

    LLM-006: Validates the structured result inside the content-retry budget.
    LLM-011: Sanitizes job description to prevent prompt injection.
    """
    keywords_str = _prepare_keywords_for_prompt(job_keywords)
    output_language = get_language_name(language)

    selected_prompt_id = prompt_id or DEFAULT_IMPROVE_PROMPT_ID
    prompt_template = IMPROVE_RESUME_PROMPTS.get(
        selected_prompt_id, IMPROVE_RESUME_PROMPTS[DEFAULT_IMPROVE_PROMPT_ID]
    )
    if selected_prompt_id not in CRITICAL_TRUTHFULNESS_RULES:
        logger.warning(
            "Missing truthfulness rules for prompt '%s'; using default rules.",
            selected_prompt_id,
        )
    truthfulness_rules = CRITICAL_TRUTHFULNESS_RULES.get(
        selected_prompt_id, CRITICAL_TRUTHFULNESS_RULES[DEFAULT_IMPROVE_PROMPT_ID]
    )

    # LLM-011: Sanitize job description to prevent prompt injection
    sanitized_jd = _sanitize_user_input(job_description)

    # Use structured JSON when available for higher-fidelity LLM input,
    # but fall back to raw markdown if the structured data has truncated
    # (year-only) dates — the markdown preserves months from the original PDF.
    if original_resume_data is not None:
        if _has_month_in_dates(original_resume_data):
            resume_input = json.dumps(original_resume_data)
        else:
            logger.info(
                "Structured resume data has year-only dates; using raw markdown "
                "to preserve month precision."
            )
            resume_input = original_resume
    else:
        resume_input = original_resume

    prompt = prompt_template.format(
        job_description=sanitized_jd,
        job_keywords=keywords_str,
        original_resume=resume_input,
        schema=IMPROVE_SCHEMA_EXAMPLE,
        output_language=output_language,
        critical_truthfulness_rules=truthfulness_rules,
    )

    result = await complete_json(
        prompt=prompt,
        system_prompt="You are an expert resume editor. Output only valid JSON.",
        max_tokens=8192,
        response_validator=_validate_resume_result,
    )
    return _validate_resume_result(result)


def _format_entry_label(parts: list[str], fallback: str) -> str:
    label = " | ".join([part for part in parts if part])
    return label if label else fallback


def _format_experience_entry(entry: dict[str, Any], index: int) -> str:
    return _format_entry_label(
        [
            entry.get("title", ""),
            entry.get("company", ""),
            entry.get("years", ""),
        ],
        f"Work experience #{index + 1}",
    )


def _format_education_entry(entry: dict[str, Any], index: int) -> str:
    return _format_entry_label(
        [
            entry.get("degree", ""),
            entry.get("institution", ""),
            entry.get("years", ""),
        ],
        f"Education #{index + 1}",
    )


def _format_project_entry(entry: dict[str, Any], index: int) -> str:
    return _format_entry_label(
        [
            entry.get("name", ""),
            entry.get("role", ""),
            entry.get("years", ""),
        ],
        f"Project #{index + 1}",
    )


def _normalize_entry(
    entry: dict[str, Any],
    ignore_keys: set[str] | None,
) -> dict[str, Any]:
    """Return an entry dict with ignored keys removed for diff comparisons.

    Ignored keys are excluded so entry-level change detection can skip fields
    that are diffed separately (e.g., description lists).
    """
    if ignore_keys is None:
        return entry
    return {key: value for key, value in entry.items() if key not in ignore_keys}


def _append_entry_changes(
    changes: list[ResumeFieldDiff],
    field_key: str,
    field_type: str,
    original_items: list[dict[str, Any]],
    improved_items: list[dict[str, Any]],
    formatter: Callable[[dict[str, Any], int], str],
    ignore_keys: set[str] | None = None,
) -> None:
    min_len = min(len(original_items), len(improved_items))

    for idx in range(min_len):
        original_entry = original_items[idx]
        improved_entry = improved_items[idx]
        if _normalize_entry(original_entry, ignore_keys) != _normalize_entry(
            improved_entry, ignore_keys
        ):
            changes.append(
                ResumeFieldDiff(
                    field_path=f"{field_key}[{idx}]",
                    field_type=field_type,
                    change_type="modified",
                    original_value=formatter(original_entry, idx),
                    new_value=formatter(improved_entry, idx),
                    confidence="medium",
                )
            )

    for idx in range(min_len, len(improved_items)):
        changes.append(
            ResumeFieldDiff(
                field_path=f"{field_key}[{idx}]",
                field_type=field_type,
                change_type="added",
                new_value=formatter(improved_items[idx], idx),
                confidence="high",
            )
        )

    for idx in range(min_len, len(original_items)):
        changes.append(
            ResumeFieldDiff(
                field_path=f"{field_key}[{idx}]",
                field_type=field_type,
                change_type="removed",
                original_value=formatter(original_items[idx], idx),
                confidence="medium",
            )
        )


def _normalize_string_list(value: Any, field_name: str) -> list[str]:
    """Normalize string list values and log any non-string entries.

    Accepts lists of strings or objects containing name/label/value keys.
    """
    if not isinstance(value, list):
        return []
    normalized: list[str] = []
    invalid_count = 0
    for item in value:
        if isinstance(item, str):
            stripped = item.strip()
            if stripped:
                normalized.append(stripped)
            continue
        if isinstance(item, dict):
            candidate = item.get("name") or item.get("label") or item.get("value")
            if isinstance(candidate, str):
                stripped = candidate.strip()
                if stripped:
                    normalized.append(stripped)
                else:
                    invalid_count += 1
            else:
                invalid_count += 1
            continue
        if item is None:
            continue
        invalid_count += 1
    if invalid_count:
        logger.warning(
            "Skipped non-string entries in %s: %d", field_name, invalid_count
        )
    return normalized


def _build_string_index(value: Any, field_name: str) -> dict[str, str]:
    """Build a case-insensitive index for string list comparisons."""
    items = _normalize_string_list(value, field_name)
    index: dict[str, str] = {}
    for item in items:
        key = item.casefold()
        if key not in index:
            index[key] = item
    return index


def _extract_description_list(entry: Any) -> list[str]:
    if not isinstance(entry, dict):
        return []
    return _normalize_string_list(
        entry.get("description", []), "workExperience.description"
    )


def _append_list_changes(
    changes: list[ResumeFieldDiff],
    field_path: str,
    field_type: str,
    original_items: list[str],
    improved_items: list[str],
    confidences: DiffConfidence,
) -> None:
    matcher = SequenceMatcher(a=original_items, b=improved_items, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            for item in original_items[i1:i2]:
                changes.append(
                    ResumeFieldDiff(
                        field_path=field_path,
                        field_type=field_type,
                        change_type="removed",
                        original_value=item,
                        confidence=confidences.removed,
                    )
                )
        elif tag == "insert":
            for item in improved_items[j1:j2]:
                changes.append(
                    ResumeFieldDiff(
                        field_path=field_path,
                        field_type=field_type,
                        change_type="added",
                        new_value=item,
                        confidence=confidences.added,
                    )
                )
        elif tag == "replace":
            original_segment = original_items[i1:i2]
            improved_segment = improved_items[j1:j2]
            segment_len = max(len(original_segment), len(improved_segment))
            for offset in range(segment_len):
                original_value = (
                    original_segment[offset] if offset < len(original_segment) else None
                )
                new_value = (
                    improved_segment[offset] if offset < len(improved_segment) else None
                )
                if original_value is not None and new_value is not None:
                    changes.append(
                        ResumeFieldDiff(
                            field_path=field_path,
                            field_type=field_type,
                            change_type="modified",
                            original_value=original_value,
                            new_value=new_value,
                            confidence=confidences.modified,
                        )
                    )
                elif new_value is not None:
                    changes.append(
                        ResumeFieldDiff(
                            field_path=field_path,
                            field_type=field_type,
                            change_type="added",
                            new_value=new_value,
                            confidence=confidences.added,
                        )
                    )
                elif original_value is not None:
                    changes.append(
                        ResumeFieldDiff(
                            field_path=field_path,
                            field_type=field_type,
                            change_type="removed",
                            original_value=original_value,
                            confidence=confidences.removed,
                        )
                    )


def calculate_resume_diff(
    original: dict[str, Any],
    improved: dict[str, Any],
) -> tuple[ResumeDiffSummary, list[ResumeFieldDiff]]:
    """Compute the diff between original and improved resumes.

    Args:
        original: Original resume data dict
        improved: Improved resume data dict

    Returns:
        (diff summary, detailed change list)
    """
    changes: list[ResumeFieldDiff] = []

    # 1. Compare summary
    original_summary = (original.get("summary") or "").strip()
    improved_summary = (improved.get("summary") or "").strip()
    if original_summary != improved_summary:
        if original_summary and not improved_summary:
            change_type = "removed"
        elif improved_summary and not original_summary:
            change_type = "added"
        else:
            change_type = "modified"
        changes.append(
            ResumeFieldDiff(
                field_path="summary",
                field_type="summary",
                change_type=change_type,
                original_value=original_summary or None,
                new_value=improved_summary or None,
                confidence="medium",
            )
        )

    # 2. Compare skills (order changes are intentionally ignored)
    orig_skills = _build_string_index(
        original.get("additional", {}).get("technicalSkills", []),
        "additional.technicalSkills",
    )
    new_skills = _build_string_index(
        improved.get("additional", {}).get("technicalSkills", []),
        "additional.technicalSkills",
    )
    orig_skill_keys = set(orig_skills)
    new_skill_keys = set(new_skills)
    for skill_key in new_skill_keys - orig_skill_keys:
        changes.append(
            ResumeFieldDiff(
                field_path="additional.technicalSkills",
                field_type="skill",
                change_type="added",
                new_value=new_skills[skill_key],
                confidence="high",  # Newly added skills are high risk
            )
        )

    for skill_key in orig_skill_keys - new_skill_keys:
        changes.append(
            ResumeFieldDiff(
                field_path="additional.technicalSkills",
                field_type="skill",
                change_type="removed",
                original_value=orig_skills[skill_key],
                confidence="medium",
            )
        )

    # 3. Compare work experience descriptions
    original_experiences = original.get("workExperience", [])
    improved_experiences = improved.get("workExperience", [])
    max_experience_len = max(len(original_experiences), len(improved_experiences))
    confidences = DiffConfidence(added="medium", removed="low", modified="medium")
    for idx in range(max_experience_len):
        original_entry = (
            original_experiences[idx] if idx < len(original_experiences) else None
        )
        improved_entry = (
            improved_experiences[idx] if idx < len(improved_experiences) else None
        )
        if not original_entry and not improved_entry:
            continue
        _append_list_changes(
            changes,
            field_path=f"workExperience[{idx}].description",
            field_type="description",
            original_items=_extract_description_list(original_entry),
            improved_items=_extract_description_list(improved_entry),
            confidences=confidences,
        )

    # Project descriptions are separate changes too. Excluding them from the
    # entry-level comparison prevents a rewritten description from appearing
    # as a project metadata change with identical name/role/date labels.
    original_projects = original.get("personalProjects", [])
    improved_projects = improved.get("personalProjects", [])
    max_project_len = max(len(original_projects), len(improved_projects))
    for idx in range(max_project_len):
        original_entry = (
            original_projects[idx] if idx < len(original_projects) else None
        )
        improved_entry = (
            improved_projects[idx] if idx < len(improved_projects) else None
        )
        if not original_entry and not improved_entry:
            continue
        _append_list_changes(
            changes,
            field_path=f"personalProjects[{idx}].description",
            field_type="project",
            original_items=_extract_description_list(original_entry),
            improved_items=_extract_description_list(improved_entry),
            confidences=confidences,
        )

    # 4. Compare certifications (order changes are intentionally ignored)
    orig_certs = _build_string_index(
        original.get("additional", {}).get("certificationsTraining", []),
        "additional.certificationsTraining",
    )
    new_certs = _build_string_index(
        improved.get("additional", {}).get("certificationsTraining", []),
        "additional.certificationsTraining",
    )
    orig_cert_keys = set(orig_certs)
    new_cert_keys = set(new_certs)
    for cert_key in new_cert_keys - orig_cert_keys:
        changes.append(
            ResumeFieldDiff(
                field_path="additional.certificationsTraining",
                field_type="certification",
                change_type="added",
                new_value=new_certs[cert_key],
                confidence="high",
            )
        )

    for cert_key in orig_cert_keys - new_cert_keys:
        changes.append(
            ResumeFieldDiff(
                field_path="additional.certificationsTraining",
                field_type="certification",
                change_type="removed",
                original_value=orig_certs[cert_key],
                confidence="medium",
            )
        )

    # 4b. Compare education descriptions (a single string per entry, not a list)
    original_education = original.get("education", [])
    improved_education = improved.get("education", [])
    for idx in range(max(len(original_education), len(improved_education))):
        orig_entry = original_education[idx] if idx < len(original_education) else None
        impr_entry = improved_education[idx] if idx < len(improved_education) else None
        orig_desc = (
            str(orig_entry.get("description") or "").strip()
            if isinstance(orig_entry, dict)
            else ""
        )
        impr_desc = (
            str(impr_entry.get("description") or "").strip()
            if isinstance(impr_entry, dict)
            else ""
        )
        if orig_desc == impr_desc:
            continue
        if orig_desc and not impr_desc:
            change_type = "removed"
        elif impr_desc and not orig_desc:
            change_type = "added"
        else:
            change_type = "modified"
        changes.append(
            ResumeFieldDiff(
                field_path=f"education[{idx}].description",
                field_type="education",
                change_type=change_type,
                original_value=orig_desc or None,
                new_value=impr_desc or None,
                confidence="medium",
            )
        )

    # 4c. Compare languages (order changes are intentionally ignored)
    orig_langs = _build_string_index(
        original.get("additional", {}).get("languages", []),
        "additional.languages",
    )
    new_langs = _build_string_index(
        improved.get("additional", {}).get("languages", []),
        "additional.languages",
    )
    for lang_key in set(new_langs) - set(orig_langs):
        changes.append(
            ResumeFieldDiff(
                field_path="additional.languages",
                field_type="language",
                change_type="added",
                new_value=new_langs[lang_key],
                confidence="high",
            )
        )
    for lang_key in set(orig_langs) - set(new_langs):
        changes.append(
            ResumeFieldDiff(
                field_path="additional.languages",
                field_type="language",
                change_type="removed",
                original_value=orig_langs[lang_key],
                confidence="medium",
            )
        )

    # 4d. Compare awards (order changes are intentionally ignored)
    orig_awards = _build_string_index(
        original.get("additional", {}).get("awards", []),
        "additional.awards",
    )
    new_awards = _build_string_index(
        improved.get("additional", {}).get("awards", []),
        "additional.awards",
    )
    for award_key in set(new_awards) - set(orig_awards):
        changes.append(
            ResumeFieldDiff(
                field_path="additional.awards",
                field_type="award",
                change_type="added",
                new_value=new_awards[award_key],
                confidence="high",
            )
        )
    for award_key in set(orig_awards) - set(new_awards):
        changes.append(
            ResumeFieldDiff(
                field_path="additional.awards",
                field_type="award",
                change_type="removed",
                original_value=orig_awards[award_key],
                confidence="medium",
            )
        )

    # 5. Compare added/removed/modified entries
    # Descriptions are diffed separately; ignore them when detecting entry-level changes.
    _append_entry_changes(
        changes,
        "workExperience",
        "experience",
        original.get("workExperience", []),
        improved.get("workExperience", []),
        _format_experience_entry,
        {"description"},
    )
    _append_entry_changes(
        changes,
        "education",
        "education",
        original.get("education", []),
        improved.get("education", []),
        _format_education_entry,
        {
            "description"
        },  # diffed separately in step 4b — avoid duplicate entry-level diffs
    )
    _append_entry_changes(
        changes,
        "personalProjects",
        "project",
        original.get("personalProjects", []),
        improved.get("personalProjects", []),
        _format_project_entry,
        {"description", "descriptionStyles"},
    )

    # 6. Build summary
    summary = ResumeDiffSummary(
        total_changes=len(changes),
        skills_added=len(
            [c for c in changes if c.field_type == "skill" and c.change_type == "added"]
        ),
        skills_removed=len(
            [
                c
                for c in changes
                if c.field_type == "skill" and c.change_type == "removed"
            ]
        ),
        descriptions_modified=len(
            [
                c
                for c in changes
                if c.field_type == "description" and c.change_type == "modified"
            ]
        ),
        certifications_added=len(
            [
                c
                for c in changes
                if c.field_type == "certification" and c.change_type == "added"
            ]
        ),
        high_risk_changes=len([c for c in changes if c.confidence == "high"]),
    )

    return summary, changes


def generate_improvements(
    job_keywords: dict[str, Any], language: str = "en"
) -> list[dict[str, Any]]:
    """Generate improvement suggestions based on job keywords.

    Args:
        job_keywords: Extracted job keywords

    Returns:
        List of improvement suggestions
    """
    improvements = []
    polish = language.casefold().startswith("pl")

    # Generate suggestions based on required skills
    required_skills = job_keywords.get("required_skills", [])
    for skill in required_skills[:3]:  # Top 3 required skills
        improvements.append(
            {
                "suggestion": (
                    f"Dodaj „{skill}” tylko wtedy, gdy potwierdza je Twoje doświadczenie."
                    if polish
                    else f"Add “{skill}” only if your experience supports it."
                ),
                "lineNumber": None,
            }
        )

    # Generate suggestions based on key responsibilities
    responsibilities = job_keywords.get("key_responsibilities", [])
    for resp in responsibilities[:2]:  # Top 2 responsibilities
        improvements.append(
            {
                "suggestion": (
                    f"Jeśli potwierdzają to Twoje zadania, pokaż w CV: {resp}"
                    if polish
                    else f"If this reflects your work, show it in your resume: {resp}"
                ),
                "lineNumber": None,
            }
        )

    # Default improvement if none generated
    if not improvements:
        improvements.append(
            {
                "suggestion": (
                    "Sprawdź, czy CV pokazuje doświadczenie potwierdzające wymagania oferty."
                    if polish
                    else "Check that your resume shows experience supporting the job requirements."
                ),
                "lineNumber": None,
            }
        )

    return improvements
