"""Deterministic preservation at the final AI-authored resume seam."""

from __future__ import annotations

import copy
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from app.schemas.models import (
    SKILL_ROW_BREAK,
    has_skill_row_layout,
    skills_end_in_open_label,
)

GROUNDING_REVIEW_CODE = "GROUNDING_REVIEW_REQUIRED"
_GROUNDING_REVIEW_THRESHOLD = 0.45

_ENTRY_FIELDS: dict[str, tuple[str, ...]] = {
    "workExperience": ("company", "title"),
    "education": ("institution", "degree"),
    "personalProjects": ("name", "role"),
    "customItems": ("title", "subtitle"),
}
_TRANSLATABLE_ENTRY_LABELS: dict[str, tuple[str, ...]] = {
    "workExperience": ("title",),
}
_ENGLISH_SECTION_LABELS: dict[str, str] = {
    "dane osobowe": "Personal Information",
    "personal info": "Personal Information",
    "personal information": "Personal Information",
    "podsumowanie": "Summary",
    "summary": "Summary",
    "profil": "Profile",
    "profile": "Profile",
    "doświadczenie": "Experience",
    "doswiadczenie": "Experience",
    "doświadczenie zawodowe": "Experience",
    "doswiadczenie zawodowe": "Experience",
    "experience": "Experience",
    "work experience": "Experience",
    "wykształcenie": "Education",
    "wyksztalcenie": "Education",
    "education": "Education",
    "projekty": "Projects",
    "projekty osobiste": "Projects",
    "projects": "Projects",
    "personal projects": "Projects",
    "umiejętności": "Skills",
    "umiejetnosci": "Skills",
    "kompetencje": "Skills",
    "umiejętności i nagrody": "Skills",
    "umiejetnosci i nagrody": "Skills",
    "umiejętności i certyfikaty": "Skills",
    "umiejetnosci i certyfikaty": "Skills",
    "skills": "Skills",
    "skills & awards": "Skills",
    "dodatkowe informacje": "Additional Information",
    "additional information": "Additional Information",
    "certyfikaty": "Certifications",
    "certifications": "Certifications",
    "języki": "Languages",
    "jezyki": "Languages",
    "languages": "Languages",
    "nagrody": "Awards",
    "awards": "Awards",
}
_HEAVY_SECTION_LABELS: dict[str, dict[str, str]] = {
    "languages": {
        "en": "Languages",
        "es": "Idiomas",
        "zh": "语言",
        "ja": "言語",
        "pt-br": "Idiomas",
        "fr": "Langues",
        "de": "Sprachen",
        "ko": "언어",
        "pl": "Języki",
    },
    "certificates and licenses": {
        "en": "Certificates and licenses",
        "es": "Certificados y licencias",
        "zh": "证书和执照",
        "ja": "資格・免許",
        "pt-br": "Certificados e licenças",
        "fr": "Certificats et licences",
        "de": "Zertifikate und Lizenzen",
        "ko": "자격증 및 면허",
        "pl": "Certyfikaty i licencje",
    },
}
_HEAVY_LANGUAGE_CODES = {
    "english": "en",
    "spanish": "es",
    "chinese (simplified)": "zh",
    "japanese": "ja",
    "brazilian portuguese": "pt-br",
    "french": "fr",
    "german": "de",
    "korean": "ko",
    "polish": "pl",
}
_PROTECTED_FIELDS: dict[str, tuple[str, ...]] = {
    "workExperience": ("id", "title", "company", "location", "years", "condensed"),
    "education": ("id", "institution", "degree", "years"),
    "personalProjects": (
        "id",
        "name",
        "role",
        "years",
        "github",
        "website",
        "condensed",
    ),
    "customItems": ("id", "title", "subtitle", "location", "years"),
}
# Yes/no entry flags: a missing key reads as false, so legacy data compares equal.
_FLAG_FIELDS = frozenset({"condensed"})
_TOKEN_RE = re.compile(r"[\w+#./-]+", re.UNICODE)
_NUMBER_RE = re.compile(
    r"(?<![\w.])(?P<currency>[$€£])?(?P<number>"
    r"(?:\d{1,3}(?:[ ,.\u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
    r")"
    r"(?:\s*(?P<unit>thousand|million|billion|percent|times|ms|gb|mb|tb|[kmb%x]))?"
    r"(?![A-Za-z])",
    re.IGNORECASE,
)
_NUMBER_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_NUMBER_WORD_VALUES: dict[str, int] = {
    # Polish cardinal numbers and common inflections.
    "zero": 0,
    "jeden": 1,
    "jedna": 1,
    "jedno": 1,
    "jedną": 1,
    "jednym": 1,
    "jednej": 1,
    "dwa": 2,
    "dwie": 2,
    "dwóch": 2,
    "dwoma": 2,
    "trzy": 3,
    "trzech": 3,
    "cztery": 4,
    "czterech": 4,
    "pięć": 5,
    "pięciu": 5,
    "sześć": 6,
    "sześciu": 6,
    "siedem": 7,
    "siedmiu": 7,
    "osiem": 8,
    "ośmiu": 8,
    "dziewięć": 9,
    "dziewięciu": 9,
    "dziesięć": 10,
    "dziesięciu": 10,
    "jedenaście": 11,
    "dwanaście": 12,
    "trzynaście": 13,
    "czternaście": 14,
    "piętnaście": 15,
    "szesnaście": 16,
    "siedemnaście": 17,
    "osiemnaście": 18,
    "dziewiętnaście": 19,
    "dwadzieścia": 20,
    "trzydzieści": 30,
    "czterdzieści": 40,
    "pięćdziesiąt": 50,
    "sześćdziesiąt": 60,
    "siedemdziesiąt": 70,
    "osiemdziesiąt": 80,
    "dziewięćdziesiąt": 90,
    "sto": 100,
    "dwieście": 200,
    "trzysta": 300,
    "czterysta": 400,
    "pięćset": 500,
    "sześćset": 600,
    "siedemset": 700,
    "osiemset": 800,
    "dziewięćset": 900,
    "tysiąc": 1_000,
    "tysiące": 1_000,
    "tysięcy": 1_000,
    "milion": 1_000_000,
    "miliony": 1_000_000,
    "milionów": 1_000_000,
    # English cardinal numbers, for CVs whose rewrites switch digit style.
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
    "thousand": 1_000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
}
_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "the",
        "to",
        "using",
        "with",
    }
)


def _normalized(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def localize_heavy_section_labels(
    resume: dict[str, Any], target_language: str
) -> dict[str, Any]:
    """Localize standard Heavy CV section labels while preserving custom names."""
    normalized_language = _normalized(target_language)
    language_code = _HEAVY_LANGUAGE_CODES.get(normalized_language, normalized_language)
    checked = copy.deepcopy(resume)
    sections = checked.get("sectionMeta")
    if not isinstance(sections, list):
        return checked

    for section in sections:
        if not isinstance(section, dict):
            continue
        display_name = section.get("displayName")
        if not isinstance(display_name, str):
            continue
        label = _normalized(display_name).replace("&", "and")
        if label == "languages":
            canonical_label = "languages"
        elif label in {"certificates and licenses", "certifications and licenses"}:
            canonical_label = "certificates and licenses"
        else:
            continue
        localized = _HEAVY_SECTION_LABELS[canonical_label].get(language_code)
        if localized:
            section["displayName"] = localized
    return checked


_RONALDINHO_SECTION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "personalInfo": "Personal information",
        "summary": "Summary",
        "workExperience": "Experience",
        "education": "Education",
        "personalProjects": "Projects",
        "additional": "Skills",
        "preset:languages": "Languages",
        "preset:certificates": "Certificates and licenses",
        "preset:awards": "Awards and honors",
        "preset:projects": "Projects / portfolio",
    },
    "pl": {
        "personalInfo": "Dane osobowe",
        "summary": "Podsumowanie",
        "workExperience": "Doświadczenie",
        "education": "Wykształcenie",
        "personalProjects": "Projekty",
        "additional": "Umiejętności",
        "preset:languages": "Języki",
        "preset:certificates": "Certyfikaty",
        "preset:awards": "Nagrody",
        "preset:projects": "Projekty / portfolio",
    },
}


def localize_ronaldinho_section_labels(
    resume: dict[str, Any], target_language: str
) -> dict[str, Any]:
    """Set standard RONALDINHO section headings to the offer language."""
    language_code = _normalized(target_language)
    labels = _RONALDINHO_SECTION_LABELS.get(language_code)
    if not labels:
        return resume
    localized = copy.deepcopy(resume)
    sections = localized.get("sectionMeta")
    if not isinstance(sections, list):
        return localized
    for section in sections:
        if not isinstance(section, dict):
            continue
        key = section.get("key")
        if isinstance(key, str) and key in labels:
            section["displayName"] = labels[key]
    return localized


def _identity(
    entry: dict[str, Any], section: str, *, allow_translated_titles: bool = False
) -> tuple[str, ...]:
    entry_id = entry.get("id")
    if isinstance(entry_id, int) and entry_id != 0:
        return ("id", str(entry_id))
    return (
        "fields",
        *(
            _normalized(entry.get(field))
            for field in _ENTRY_FIELDS[section]
            if not (
                allow_translated_titles
                and field in _TRANSLATABLE_ENTRY_LABELS.get(section, ())
            )
        ),
    )


def _matching_source_index(
    candidate: dict[str, Any],
    source_entries: list[dict[str, Any]],
    available: set[int],
    section: str,
    *,
    allow_translated_titles: bool = False,
) -> int | None:
    candidate_id = candidate.get("id")
    if isinstance(candidate_id, int) and candidate_id != 0:
        for index in sorted(available):
            if source_entries[index].get("id") == candidate_id:
                return index

    identity_fields = _ENTRY_FIELDS[section]
    if allow_translated_titles:
        identity_fields = tuple(
            field
            for field in identity_fields
            if field not in _TRANSLATABLE_ENTRY_LABELS.get(section, ())
        )
    candidate_identity = tuple(
        _normalized(candidate.get(field)) for field in identity_fields
    )
    if not any(candidate_identity):
        return None
    matches = [
        index
        for index in sorted(available)
        if tuple(
            _normalized(source_entries[index].get(field)) for field in identity_fields
        )
        == candidate_identity
    ]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    candidate_description = candidate.get("description")
    candidate_text = (
        " ".join(str(row) for row in candidate_description)
        if isinstance(candidate_description, list)
        else str(candidate_description or "")
    )
    return max(
        matches,
        key=lambda index: (
            _similarity(
                " ".join(
                    str(row) for row in source_entries[index].get("description", [])
                )
                if isinstance(source_entries[index].get("description"), list)
                else str(source_entries[index].get("description") or ""),
                candidate_text,
            ),
            -index,
        ),
    )


def _tokens(text: str) -> set[str]:
    return {
        token.casefold()
        for token in _TOKEN_RE.findall(text)
        if len(token) > 1 and token.casefold() not in _STOP_WORDS
    }


def _similarity(left: str, right: str) -> float:
    left_normalized = _normalized(left)
    right_normalized = _normalized(right)
    if left_normalized == right_normalized:
        return 1.0
    left_tokens = _tokens(left_normalized)
    right_tokens = _tokens(right_normalized)
    overlap = len(left_tokens & right_tokens) / max(
        1, max(len(left_tokens), len(right_tokens))
    )
    sequence = SequenceMatcher(None, left_normalized, right_normalized).ratio()
    if left_tokens < right_tokens or right_tokens < left_tokens:
        # Character similarity must not hide a material expansion or truncation
        # when every token on the shorter side happens to match.
        return overlap * sequence
    return max(overlap, sequence)


def _is_date_like_number(text: str, match: re.Match[str]) -> bool:
    """Return whether a bare four-digit number appears in date context."""
    prefix = text[max(0, match.start() - 24) : match.start()].casefold()
    suffix = text[match.end() : min(len(text), match.end() + 16)].casefold()
    month = (
        r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
        r"dec(?:ember)?)"
    )
    return bool(
        re.search(rf"\b{month}\s*$", prefix)
        or (
            re.search(r"\b(?:in|since|during|from|until|through|between)\s*$", prefix)
            and re.match(r"^\s*(?:$|[,.;:)])", suffix)
        )
        or re.search(r"\b\d{4}\s*[-–—/]\s*$", prefix)
        or re.match(r"^\s*[-–—/]\s*(?:\d{4}|present|current)\b", suffix)
    )


def _parse_number_value(raw_number: str) -> Decimal:
    """Normalize common thousands and decimal separators before comparison."""
    value = re.sub(r"[ \u00a0\u202f]", "", raw_number)
    separators = [separator for separator in ",." if separator in value]
    if len(separators) == 2:
        decimal_separator = max(separators, key=value.rfind)
        grouping_separator = "." if decimal_separator == "," else ","
        value = value.replace(grouping_separator, "").replace(decimal_separator, ".")
    elif separators:
        separator = separators[0]
        groups = value.split(separator)
        if len(groups) > 2 or (len(groups) == 2 and len(groups[1]) == 3):
            value = "".join(groups)
        else:
            value = value.replace(separator, ".")
    return Decimal(value)


def _number_word_claims(text: str) -> Counter[str]:
    """Extract Polish and English cardinal-number phrases as numeric claims."""
    tokens = [match.group(0).casefold() for match in _NUMBER_WORD_RE.finditer(text)]
    claims: Counter[str] = Counter()
    index = 0
    while index < len(tokens):
        if tokens[index] not in _NUMBER_WORD_VALUES:
            index += 1
            continue

        total = 0
        group = 0
        end = index
        previous_was_scale = False
        while end < len(tokens):
            if (
                tokens[end] in {"and", "i"}
                and previous_was_scale
                and end + 1 < len(tokens)
                and tokens[end + 1] in _NUMBER_WORD_VALUES
            ):
                end += 1
                previous_was_scale = False
                continue
            if tokens[end] not in _NUMBER_WORD_VALUES:
                break
            value = _NUMBER_WORD_VALUES[tokens[end]]
            if value >= 1_000:
                total += max(group, 1) * value
                group = 0
                previous_was_scale = True
            elif value == 100:
                group = max(group, 1) * value
                previous_was_scale = True
            else:
                group += value
                previous_was_scale = False
            end += 1

        claims[f":{total + group}"] += 1
        index = end
    return claims


def _novel_numbers(source: str, candidate: str) -> bool:
    def numeric_claims(text: str) -> Counter[str]:
        # A scale word matched as part of "50 thousand" or "1 million" is
        # already represented by the numeric token, so do not count it twice.
        word_text = _NUMBER_RE.sub(" ", text)
        claims: Counter[str] = _number_word_claims(word_text)
        for match in _NUMBER_RE.finditer(text):
            raw_number = match.group("number")
            unit = (match.group("unit") or "").casefold()
            prefix = text[max(0, match.start() - 16) : match.start()].casefold()
            if re.search(r"(?:python|node(?:\.js)?|java|version|v)\s*$", prefix):
                continue
            if not unit and not match.group("currency"):
                try:
                    integer = int(raw_number)
                except ValueError:
                    integer = 0
                if 1900 <= integer <= 2100 and _is_date_like_number(text, match):
                    continue
            try:
                value = _parse_number_value(raw_number)
            except InvalidOperation:
                continue
            scale = {
                "k": 1_000,
                "thousand": 1_000,
                "m": 1_000_000,
                "million": 1_000_000,
                "b": 1_000_000_000,
                "billion": 1_000_000_000,
            }.get(unit, 1)
            value *= scale
            normalized_value = format(value.normalize(), "f")
            kind = (
                match.group("currency")
                or ("%" if unit in {"%", "percent"} else "")
                or ("x" if unit in {"x", "times"} else "")
                or (unit if unit in {"ms", "gb", "mb", "tb"} else "")
            )
            claims[f"{kind}:{normalized_value}"] += 1
        return claims

    source_numbers = numeric_claims(source)
    candidate_numbers = numeric_claims(candidate)
    return any(
        count > source_numbers[value] for value, count in candidate_numbers.items()
    )


def _summary_fact_text(source: dict[str, Any]) -> str:
    """Collect source prose and qualifications usable in a tailored summary."""
    values: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key not in {"id", "years", "phone", "email", "website", "github"}:
                    collect(item)

    for section in (
        "summary",
        "workExperience",
        "personalProjects",
        "education",
        "additional",
        "customSections",
    ):
        collect(source.get(section))
    return " ".join(values)


def _normalized_candidate_rows(
    value: Any, *, one_row_per_item: bool = False
) -> list[str]:
    """Mirror ResumeData's newline and bullet cleanup before preservation.

    With ``one_row_per_item`` a multi-line item is collapsed into a single row,
    so a rewrite of one harness-chosen bullet can never displace another.
    """
    if not isinstance(value, list):
        return []
    rows: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        lines: list[str] = []
        for raw_line in re.split(r"\r?\n+", item):
            line = re.sub(r"^\s*(?:[-*•‣◦▪▫]+|\d+[.)])\s*", "", raw_line).strip()
            if line:
                lines.append(line)
        if one_row_per_item and lines:
            rows.append(" ".join(lines))
        else:
            rows.extend(lines)
    return rows


def _best_source_row(
    candidate: str,
    source_rows: list[str],
    available: set[int],
) -> tuple[int, float] | None:
    if not available:
        return None
    scored = [
        (_similarity(source_rows[index], candidate), index) for index in available
    ]
    score, index = max(scored, key=lambda item: (item[0], -item[1]))
    return index, score


def _merge_description_rows(
    source_entry: dict[str, Any],
    candidate_entry: dict[str, Any],
    *,
    allow_review_claims: bool,
    allow_appended_rows: bool,
    allow_removed_rows: bool = False,
    fixed_rows: bool = False,
    allow_restructured_rows: bool = False,
    allow_novel_claims: bool = False,
) -> tuple[list[str], list[str]]:
    source_rows = source_entry.get("description")
    candidate_rows = candidate_entry.get("description")
    if not isinstance(source_rows, list):
        return [], []
    source_text = " ".join(str(row) for row in source_rows)
    candidate_list = _normalized_candidate_rows(
        candidate_rows, one_row_per_item=fixed_rows
    )
    source_styles = source_entry.get("descriptionStyles")
    styles = source_styles if isinstance(source_styles, list) else []
    if allow_restructured_rows and not fixed_rows:
        if candidate_list and (
            allow_novel_claims
            or not _novel_numbers(source_text, " ".join(candidate_list))
        ):
            candidate_styles = candidate_entry.get("descriptionStyles")
            styles = [
                candidate_styles[i]
                if isinstance(candidate_styles, list)
                and i < len(candidate_styles)
                and candidate_styles[i] in {"bullet", "plain"}
                else "bullet"
                for i in range(len(candidate_list))
            ]
            return candidate_list, styles
        return list(source_rows), [
            styles[i] if i < len(styles) else "bullet" for i in range(len(source_rows))
        ]
    available = set(range(len(source_rows)))
    merged_rows: list[str] = []
    merged_styles: list[str] = []

    for candidate_index, raw_candidate in enumerate(candidate_list[: len(source_rows)]):
        if not isinstance(raw_candidate, str):
            continue
        match = _best_source_row(raw_candidate, source_rows, available)
        if match is None:
            break
        source_index, score = match
        candidate_row = raw_candidate
        requires_restore = (
            not candidate_row.strip()
            or (not allow_novel_claims and _novel_numbers(source_text, candidate_row))
            or (not allow_review_claims and score < _GROUNDING_REVIEW_THRESHOLD)
        )
        if not candidate_row.strip() and candidate_index in available:
            source_index = candidate_index
        available.remove(source_index)
        source_row = str(source_rows[source_index])
        if requires_restore:
            candidate_row = source_row
        merged_rows.append(candidate_row)
        merged_styles.append(
            styles[source_index]
            if source_index < len(styles)
            and styles[source_index] in {"bullet", "plain"}
            else "bullet"
        )

    if not allow_removed_rows:
        for source_index in sorted(available):
            merged_rows.append(str(source_rows[source_index]))
            merged_styles.append(
                styles[source_index]
                if source_index < len(styles)
                and styles[source_index] in {"bullet", "plain"}
                else "bullet"
            )
    if allow_appended_rows:
        for candidate_row in candidate_list[len(source_rows) :]:
            match = _best_source_row(
                candidate_row, source_rows, set(range(len(source_rows)))
            )
            grounded = match is not None and match[1] >= _GROUNDING_REVIEW_THRESHOLD
            if (
                not allow_novel_claims and _novel_numbers(source_text, candidate_row)
            ) or (not allow_review_claims and not grounded):
                continue
            merged_rows.append(candidate_row)
            merged_styles.append("bullet")
    return merged_rows, merged_styles


def _description_contract_preserved(
    source_entry: dict[str, Any],
    candidate_entry: dict[str, Any],
    *,
    allow_appended_rows: bool = False,
    allow_removed_rows: bool = False,
    allow_restructured_rows: bool = False,
) -> bool:
    source_rows = source_entry.get("description")
    candidate_rows = candidate_entry.get("description")
    if not isinstance(source_rows, list):
        return True
    if allow_restructured_rows:
        return (
            isinstance(candidate_rows, list)
            and (bool(candidate_rows) or not source_rows)
            and all(isinstance(row, str) and row.strip() for row in candidate_rows)
            and (
                "descriptionStyles" not in source_entry
                or (
                    isinstance(candidate_entry.get("descriptionStyles"), list)
                    and len(candidate_entry["descriptionStyles"]) == len(candidate_rows)
                    and all(
                        style in {"bullet", "plain"}
                        for style in candidate_entry["descriptionStyles"]
                    )
                )
            )
        )
    if not isinstance(candidate_rows, list):
        return False
    if allow_removed_rows:
        if not allow_appended_rows and len(candidate_rows) > len(source_rows):
            return False
    elif len(candidate_rows) < len(source_rows) or (
        not allow_appended_rows and len(candidate_rows) != len(source_rows)
    ):
        return False
    if "descriptionStyles" not in source_entry:
        return True
    source_styles = source_entry.get("descriptionStyles")
    candidate_styles = candidate_entry.get("descriptionStyles")
    if not isinstance(source_styles, list) or not isinstance(candidate_styles, list):
        return False
    if len(candidate_styles) != len(candidate_rows):
        return False

    available = set(range(len(source_rows)))
    for candidate_index, candidate_row in enumerate(candidate_rows[: len(source_rows)]):
        if not isinstance(candidate_row, str):
            return False
        match = _best_source_row(candidate_row, source_rows, available)
        if match is None:
            return False
        source_index, _ = match
        available.remove(source_index)
        expected_style = (
            source_styles[source_index]
            if source_index < len(source_styles)
            and source_styles[source_index] in {"bullet", "plain"}
            else "bullet"
        )
        if candidate_styles[candidate_index] != expected_style:
            return False
    return True


def _merge_entries(
    source_entries: Any,
    candidate_entries: Any,
    section: str,
    *,
    allow_review_claims: bool,
    allow_appended_rows: bool,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    fixed_rows: bool = False,
    allow_restructured_rows: bool = False,
    allow_novel_claims: bool = False,
    allow_entry_identity_rewrite: bool = False,
    allow_translated_titles: bool = False,
) -> list[dict[str, Any]]:
    if not isinstance(source_entries, list):
        return []
    source_dicts = [entry for entry in source_entries if isinstance(entry, dict)]
    if not source_dicts:
        return []
    result: list[dict[str, Any]] = []
    available = set(range(len(source_dicts)))
    candidates = candidate_entries if isinstance(candidate_entries, list) else []
    for candidate_entry in candidates:
        if not isinstance(candidate_entry, dict):
            continue
        source_index = _matching_source_index(
            candidate_entry,
            source_dicts,
            available,
            section,
            allow_translated_titles=allow_translated_titles,
        )
        if source_index is None:
            continue
        available.remove(source_index)
        source_entry = source_dicts[source_index]
        merged = copy.deepcopy(candidate_entry)
        protected_fields = _PROTECTED_FIELDS[section]
        if allow_translated_titles and section in _TRANSLATABLE_ENTRY_LABELS:
            protected_fields = tuple(
                field
                for field in protected_fields
                if field not in _TRANSLATABLE_ENTRY_LABELS[section]
            )
        if allow_condensed_changes and section in {
            "workExperience",
            "personalProjects",
        }:
            protected_fields = tuple(
                field for field in protected_fields if field != "condensed"
            )
        if allow_entry_identity_rewrite and section in {
            "workExperience",
            "personalProjects",
        }:
            protected_fields = tuple(
                field for field in protected_fields if field in {"id", "condensed"}
            )
        for field in protected_fields:
            if field in source_entry:
                merged[field] = copy.deepcopy(source_entry[field])
            else:
                merged.pop(field, None)
        if section != "education":
            has_style_metadata = (
                "descriptionStyles" in source_entry or "descriptionStyles" in merged
            )
            rows, styles = _merge_description_rows(
                source_entry,
                merged,
                allow_review_claims=allow_review_claims,
                allow_appended_rows=allow_appended_rows,
                allow_removed_rows=allow_removed_rows,
                fixed_rows=fixed_rows,
                allow_restructured_rows=allow_restructured_rows,
                allow_novel_claims=allow_novel_claims
                and section in {"workExperience", "personalProjects"},
            )
            merged["description"] = rows
            if has_style_metadata:
                merged["descriptionStyles"] = styles
            else:
                merged.pop("descriptionStyles", None)
        else:
            source_description = source_entry.get("description")
            candidate_description = merged.get("description")
            if (
                not isinstance(source_description, str)
                or not isinstance(candidate_description, str)
                or not candidate_description.strip()
            ):
                merged["description"] = copy.deepcopy(source_description)
            elif (
                isinstance(source_description, str)
                and not (
                    allow_novel_claims
                    and section in {"workExperience", "personalProjects"}
                )
                and _novel_numbers(source_description, candidate_description)
            ):
                merged["description"] = source_description
            elif (
                isinstance(source_description, str)
                and not allow_review_claims
                and _similarity(source_description, candidate_description)
                < _GROUNDING_REVIEW_THRESHOLD
            ):
                merged["description"] = source_description
        result.append(merged)

    if not allow_removed_entries:
        for source_index in sorted(available):
            result.append(copy.deepcopy(source_dicts[source_index]))
    return result


def _merge_additional(
    source: Any, candidate: Any, *, allow_skill_rewrite: bool = False
) -> dict[str, list[str]]:
    source_dict = source if isinstance(source, dict) else {}
    candidate_dict = candidate if isinstance(candidate, dict) else {}
    result: dict[str, list[str]] = {}
    for field in (
        "technicalSkills",
        "softSkills",
        "languages",
        "certificationsTraining",
        "awards",
    ):
        source_items = [
            item for item in source_dict.get(field, []) if isinstance(item, str)
        ]
        candidate_items = [
            item for item in candidate_dict.get(field, []) if isinstance(item, str)
        ]
        if field in {"technicalSkills", "softSkills"} and allow_skill_rewrite:
            result[field] = candidate_items
            continue
        if field not in {"technicalSkills", "softSkills"}:
            remaining_source_items = Counter(_normalized(item) for item in source_items)
            preserved_candidate_items: list[str] = []
            for item in candidate_items:
                key = _normalized(item)
                if remaining_source_items[key] > 0:
                    preserved_candidate_items.append(item)
                    remaining_source_items[key] -= 1
            candidate_items = preserved_candidate_items
        elif has_skill_row_layout(source_items):
            # The user laid the skills out in rows ("---" breaks or bare "Label:"
            # lines). Keep their order so an AI rewrite cannot move skills between
            # rows; new skills go last, in a row of their own after a bare label.
            remaining_source_items = Counter(_normalized(item) for item in source_items)
            added_items: list[str] = []
            for item in candidate_items:
                key = _normalized(item)
                if remaining_source_items[key] > 0:
                    remaining_source_items[key] -= 1
                else:
                    added_items.append(item)
            if added_items and skills_end_in_open_label(source_items):
                added_items.insert(0, SKILL_ROW_BREAK)
            result[field] = [*source_items, *added_items]
            continue
        remaining_candidate_items = Counter(
            _normalized(item) for item in candidate_items
        )
        result[field] = list(candidate_items)
        for item in source_items:
            key = _normalized(item)
            if remaining_candidate_items[key] > 0:
                remaining_candidate_items[key] -= 1
            else:
                result[field].append(item)
    return result


def _merge_custom_sections(
    source: Any,
    candidate: Any,
    *,
    allow_review_claims: bool,
    allow_appended_rows: bool,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    allow_restructured_rows: bool = False,
) -> dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    candidate_dict = candidate if isinstance(candidate, dict) else {}
    result: dict[str, Any] = {}
    for key, source_section in source.items():
        if not isinstance(source_section, dict):
            result[key] = copy.deepcopy(source_section)
            continue
        candidate_section = candidate_dict.get(key)
        if not isinstance(candidate_section, dict):
            result[key] = copy.deepcopy(source_section)
            continue
        if source_section.get("sectionType") != "itemList":
            result[key] = copy.deepcopy(source_section)
            continue
        merged_section = copy.deepcopy(candidate_section)
        merged_section["sectionType"] = source_section.get("sectionType")
        merged_section["items"] = _merge_entries(
            source_section.get("items"),
            candidate_section.get("items"),
            "customItems",
            allow_review_claims=allow_review_claims,
            allow_appended_rows=allow_appended_rows,
            allow_removed_rows=allow_removed_rows,
            allow_removed_entries=allow_removed_entries,
            allow_condensed_changes=allow_condensed_changes,
            allow_restructured_rows=allow_restructured_rows,
        )
        result[key] = merged_section
    return result


def finalize_ai_resume(
    source: dict[str, Any],
    candidate: dict[str, Any],
    *,
    allow_review_claims: bool = True,
    allow_appended_rows: bool = False,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    fixed_row_sections: tuple[str, ...] = (),
    allow_restructured_rows: bool = False,
    allow_novel_claims: bool = False,
    allow_entry_identity_rewrite: bool = False,
    allow_skill_rewrite: bool = False,
    allow_headline_rewrite: bool = False,
    allow_cross_section_summary_facts: bool = False,
    allow_translated_titles: bool = False,
    target_language: str = "pl",
) -> dict[str, Any]:
    """Return a non-mutating AI result that preserves the requested source contract.

    Weakly grounded rewrites remain when ``allow_review_claims`` is true so a
    preview can present them for explicit confirmation. ``allow_novel_claims``
    applies to the summary and work/project descriptions;
    ``allow_entry_identity_rewrite`` applies only to work and project entries.
    Education and custom sections retain their normal preservation rules.
    Entries in ``fixed_row_sections`` never keep appended rows, and a multi-line
    rewrite of one of their rows stays one row.
    """
    result = copy.deepcopy(candidate) if isinstance(candidate, dict) else {}
    headline = (
        result.get("personalInfo", {}).get("title")
        if isinstance(result.get("personalInfo"), dict)
        else None
    )
    result["personalInfo"] = copy.deepcopy(source.get("personalInfo", {}))
    if allow_headline_rewrite and isinstance(headline, str) and headline.strip():
        result["personalInfo"]["title"] = headline
    source_summary = source.get("summary")
    candidate_summary = result.get("summary")
    if isinstance(source_summary, str):
        summary_fact_text = (
            _summary_fact_text(source)
            if allow_cross_section_summary_facts
            else source_summary
        )
        if not isinstance(candidate_summary, str) or not candidate_summary.strip():
            result["summary"] = source_summary
        elif (
            not allow_novel_claims
            and _novel_numbers(summary_fact_text, candidate_summary)
        ) or (
            not allow_review_claims
            and _similarity(source_summary, candidate_summary)
            < _GROUNDING_REVIEW_THRESHOLD
        ):
            result["summary"] = source_summary

    for section in ("workExperience", "education", "personalProjects"):
        result[section] = _merge_entries(
            source.get(section),
            result.get(section),
            section,
            allow_review_claims=allow_review_claims,
            allow_appended_rows=allow_appended_rows
            and section not in fixed_row_sections,
            allow_removed_rows=allow_removed_rows,
            allow_removed_entries=allow_removed_entries,
            allow_condensed_changes=allow_condensed_changes,
            fixed_rows=section in fixed_row_sections,
            allow_restructured_rows=allow_restructured_rows,
            allow_novel_claims=allow_novel_claims,
            allow_entry_identity_rewrite=allow_entry_identity_rewrite,
            allow_translated_titles=allow_translated_titles,
        )
    result["additional"] = _merge_additional(
        source.get("additional"),
        result.get("additional"),
        allow_skill_rewrite=allow_skill_rewrite,
    )
    result["customSections"] = _merge_custom_sections(
        source.get("customSections"),
        result.get("customSections"),
        allow_review_claims=allow_review_claims,
        allow_appended_rows=allow_appended_rows,
        allow_removed_rows=allow_removed_rows,
        allow_removed_entries=allow_removed_entries,
        allow_condensed_changes=allow_condensed_changes,
        allow_restructured_rows=allow_restructured_rows,
    )
    if "sectionMeta" in source:
        result["sectionMeta"] = copy.deepcopy(source["sectionMeta"])
        if target_language.casefold() in {"en", "english"}:
            for meta in result["sectionMeta"]:
                if not isinstance(meta, dict):
                    continue
                display_name = meta.get("displayName")
                if isinstance(display_name, str):
                    english_label = _ENGLISH_SECTION_LABELS.get(
                        _normalized(display_name)
                    )
                    if english_label:
                        meta["displayName"] = english_label
    return result


def _entry_map(
    entries: Any, section: str, *, allow_translated_titles: bool = False
) -> dict[tuple[str, ...], list[dict[str, Any]]]:
    result: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict):
                result[
                    _identity(
                        entry, section, allow_translated_titles=allow_translated_titles
                    )
                ].append(entry)
    return result


def _protected_field_changed(
    field: str, source_entry: dict[str, Any], candidate_entry: dict[str, Any]
) -> bool:
    if field in _FLAG_FIELDS:
        return bool(source_entry.get(field)) != bool(candidate_entry.get(field))
    return field in source_entry and source_entry.get(field) != candidate_entry.get(
        field
    )


def _entry_bucket_violation(
    source_entries: list[dict[str, Any]],
    candidate_entries: list[dict[str, Any]],
    section: str,
    *,
    allow_appended_rows: bool,
    allow_removed_rows: bool = False,
    allow_condensed_changes: bool = False,
    allow_restructured_rows: bool = False,
    allow_translated_titles: bool = False,
) -> str | None:
    """Validate one identity bucket using the finalizer's content matching."""
    available = set(range(len(source_entries)))
    for candidate_entry in candidate_entries:
        source_index = _matching_source_index(
            candidate_entry,
            source_entries,
            available,
            section,
            allow_translated_titles=allow_translated_titles,
        )
        if source_index is None:
            return "identity"
        available.remove(source_index)
        source_entry = source_entries[source_index]
        protected_fields = _PROTECTED_FIELDS[section]
        if allow_translated_titles and section in _TRANSLATABLE_ENTRY_LABELS:
            protected_fields = tuple(
                field
                for field in protected_fields
                if field not in _TRANSLATABLE_ENTRY_LABELS[section]
            )
        if allow_condensed_changes and section in {
            "workExperience",
            "personalProjects",
        }:
            protected_fields = tuple(
                field for field in protected_fields if field != "condensed"
            )
        if any(
            _protected_field_changed(field, source_entry, candidate_entry)
            for field in protected_fields
        ):
            return "identity"
        if not _description_contract_preserved(
            source_entry,
            candidate_entry,
            allow_appended_rows=allow_appended_rows,
            allow_removed_rows=allow_removed_rows,
            allow_restructured_rows=allow_restructured_rows,
        ):
            return "descriptions"
    return None


def validate_confirmed_resume(
    source: dict[str, Any],
    candidate: dict[str, Any],
    *,
    allow_appended_rows: bool = False,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    allow_restructured_rows: bool = False,
    allow_skill_rewrite: bool = False,
    allow_translated_titles: bool = False,
) -> list[str]:
    """Return stable source-contract violation codes for a confirm payload."""
    violations: list[str] = []
    if (
        isinstance(source.get("summary"), str)
        and source["summary"].strip()
        and not _normalized(candidate.get("summary"))
    ):
        violations.append("summary")

    for section in ("workExperience", "education", "personalProjects"):
        source_map = _entry_map(
            source.get(section),
            section,
            allow_translated_titles=allow_translated_titles,
        )
        candidate_map = _entry_map(
            candidate.get(section),
            section,
            allow_translated_titles=allow_translated_titles,
        )
        source_counts = Counter({key: len(value) for key, value in source_map.items()})
        candidate_counts = Counter(
            {key: len(value) for key, value in candidate_map.items()}
        )
        counts_invalid = (
            source_counts != candidate_counts
            if not allow_removed_entries
            else any(
                count > source_counts[key] for key, count in candidate_counts.items()
            )
        )
        if counts_invalid:
            violations.append(f"{section}.entries")
            continue
        for key, candidate_entries in candidate_map.items():
            source_entries = source_map[key]
            violation = _entry_bucket_violation(
                source_entries,
                candidate_entries,
                section,
                allow_appended_rows=allow_appended_rows,
                allow_removed_rows=allow_removed_rows,
                allow_condensed_changes=allow_condensed_changes,
                allow_restructured_rows=allow_restructured_rows,
                allow_translated_titles=allow_translated_titles,
            )
            if violation is not None:
                violations.append(f"{section}.{violation}")

    source_custom = source.get("customSections")
    candidate_custom = candidate.get("customSections")
    if isinstance(source_custom, dict):
        candidate_custom_dict = (
            candidate_custom if isinstance(candidate_custom, dict) else {}
        )
        if not allow_removed_entries and set(source_custom) - set(
            candidate_custom_dict
        ):
            violations.append("customSections")
        for key, source_section in source_custom.items():
            candidate_section = candidate_custom_dict.get(key)
            if not isinstance(source_section, dict) or not isinstance(
                candidate_section, dict
            ):
                continue
            if source_section.get("sectionType") != candidate_section.get(
                "sectionType"
            ):
                violations.append(f"customSections.{key}.sectionType")
                continue
            if source_section.get("sectionType") != "itemList":
                source_value = source_section.get("strings", source_section.get("text"))
                candidate_value = candidate_section.get(
                    "strings", candidate_section.get("text")
                )
                if source_value != candidate_value:
                    violations.append(f"customSections.{key}.content")
                continue
            source_map = _entry_map(source_section.get("items"), "customItems")
            candidate_map = _entry_map(candidate_section.get("items"), "customItems")
            source_counts = Counter(
                {identity: len(entries) for identity, entries in source_map.items()}
            )
            candidate_counts = Counter(
                {identity: len(entries) for identity, entries in candidate_map.items()}
            )
            counts_invalid = (
                source_counts != candidate_counts
                if not allow_removed_entries
                else any(
                    count > source_counts[identity]
                    for identity, count in candidate_counts.items()
                )
            )
            if counts_invalid:
                violations.append(f"customSections.{key}.entries")
                continue
            for identity, candidate_entries in candidate_map.items():
                source_entries = source_map[identity]
                violation = _entry_bucket_violation(
                    source_entries,
                    candidate_entries,
                    "customItems",
                    allow_appended_rows=allow_appended_rows,
                    allow_removed_rows=allow_removed_rows,
                    allow_condensed_changes=allow_condensed_changes,
                    allow_restructured_rows=allow_restructured_rows,
                )
                if violation is not None:
                    violations.append(f"customSections.{key}.{violation}")

    source_additional = source.get("additional")
    candidate_additional = candidate.get("additional")
    if isinstance(source_additional, dict):
        candidate_dict = (
            candidate_additional if isinstance(candidate_additional, dict) else {}
        )
        for field in (
            "technicalSkills",
            "softSkills",
            "languages",
            "certificationsTraining",
            "awards",
        ):
            if field in {"technicalSkills", "softSkills"} and allow_skill_rewrite:
                continue
            source_items = Counter(
                _normalized(item)
                for item in source_additional.get(field, [])
                if isinstance(item, str)
            )
            candidate_items = Counter(
                _normalized(item)
                for item in candidate_dict.get(field, [])
                if isinstance(item, str)
            )
            missing = source_items - candidate_items
            extras = candidate_items - source_items
            if missing or (field not in {"technicalSkills", "softSkills"} and extras):
                violations.append(f"additional.{field}")
    return list(dict.fromkeys(violations))


def _grounding_warning(path: str) -> str:
    return f"{GROUNDING_REVIEW_CODE}: Review {path} against the source resume."


def _entry_grounding_warnings(
    source_entries: Any,
    candidate_entries: Any,
    section: str,
    path_prefix: str,
) -> list[str]:
    warnings: list[str] = []
    if not isinstance(source_entries, list) or not isinstance(candidate_entries, list):
        return warnings
    source_dicts = [entry for entry in source_entries if isinstance(entry, dict)]
    available_entries = set(range(len(source_dicts)))
    for candidate_index, candidate_entry in enumerate(candidate_entries):
        if not isinstance(candidate_entry, dict):
            continue
        source_index = _matching_source_index(
            candidate_entry, source_dicts, available_entries, section
        )
        if source_index is None:
            continue
        available_entries.remove(source_index)
        source_entry = source_dicts[source_index]
        source_description = source_entry.get("description")
        candidate_description = candidate_entry.get("description")
        description_path = f"{path_prefix}[{candidate_index}].description"
        if isinstance(source_description, str) and isinstance(
            candidate_description, str
        ):
            if (
                _normalized(source_description) != _normalized(candidate_description)
                and _similarity(source_description, candidate_description)
                < _GROUNDING_REVIEW_THRESHOLD
            ):
                warnings.append(_grounding_warning(description_path))
            continue
        if not isinstance(source_description, list) or not isinstance(
            candidate_description, list
        ):
            continue
        available_rows = set(range(len(source_description)))
        row_assignments: dict[int, tuple[int, float]] = {}
        for row_index, row in enumerate(candidate_description):
            if not isinstance(row, str):
                continue
            exact = next(
                (
                    source_index
                    for source_index in sorted(available_rows)
                    if _normalized(source_description[source_index]) == _normalized(row)
                ),
                None,
            )
            if exact is not None:
                row_assignments[row_index] = (exact, 1.0)
                available_rows.remove(exact)
        for row_index, row in enumerate(candidate_description):
            if not isinstance(row, str) or row_index in row_assignments:
                continue
            match = _best_source_row(
                row,
                source_description,
                available_rows,
            )
            if match is None:
                continue
            source_index, score = match
            available_rows.remove(source_index)
            row_assignments[row_index] = (source_index, score)
        for row_index, row in enumerate(candidate_description):
            if not isinstance(row, str):
                continue
            assignment = row_assignments.get(row_index)
            if assignment is None:
                match = _best_source_row(
                    row, source_description, set(range(len(source_description)))
                )
                if _normalized(row) and (
                    match is None or match[1] < _GROUNDING_REVIEW_THRESHOLD
                ):
                    warnings.append(
                        _grounding_warning(f"{description_path}[{row_index}]")
                    )
                continue
            source_index, score = assignment
            if (
                _normalized(row) != _normalized(source_description[source_index])
                and score < _GROUNDING_REVIEW_THRESHOLD
            ):
                warnings.append(_grounding_warning(f"{description_path}[{row_index}]"))
    return warnings


def grounding_review_warnings(
    source: dict[str, Any], candidate: dict[str, Any]
) -> list[str]:
    """Return stable warnings for narrative rewrites with weak source overlap."""
    warnings: list[str] = []
    source_summary = source.get("summary")
    candidate_summary = candidate.get("summary")
    if (
        isinstance(source_summary, str)
        and isinstance(candidate_summary, str)
        and _normalized(source_summary) != _normalized(candidate_summary)
        and _similarity(source_summary, candidate_summary) < _GROUNDING_REVIEW_THRESHOLD
    ):
        warnings.append(_grounding_warning("summary"))

    for section in ("workExperience", "personalProjects", "education"):
        warnings.extend(
            _entry_grounding_warnings(
                source.get(section),
                candidate.get(section),
                section,
                section,
            )
        )

    source_custom = source.get("customSections")
    candidate_custom = candidate.get("customSections")
    if isinstance(source_custom, dict) and isinstance(candidate_custom, dict):
        for key, source_section in source_custom.items():
            candidate_section = candidate_custom.get(key)
            if (
                not isinstance(source_section, dict)
                or not isinstance(candidate_section, dict)
                or source_section.get("sectionType") != "itemList"
            ):
                continue
            warnings.extend(
                _entry_grounding_warnings(
                    source_section.get("items"),
                    candidate_section.get("items"),
                    "customItems",
                    f"customSections.{key}.items",
                )
            )
    return warnings
