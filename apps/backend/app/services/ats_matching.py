"""Semantic ATS matching for equivalent language proficiency labels."""

import re
import unicodedata
from typing import Any

from app.services.text_match import keyword_in_text

_LANGUAGE_PATTERNS: dict[str, re.Pattern[str]] = {
    "english": re.compile(r"\b(?:english|angielski\w*)\b", re.IGNORECASE),
    "polish": re.compile(r"\b(?:polish|polsk\w*)\b", re.IGNORECASE),
}
_CEFR_ORDER = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6}
_CEFR_PATTERN = re.compile(r"\b([ABC])\s*[- ]?([12])\b", re.IGNORECASE)
_PROFICIENCY_LEVELS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"native|mother tongue|ojczyst\w*|bilingual", re.I), "C2"),
    (
        re.compile(r"professional working proficiency|working proficiency", re.I),
        "B2",
    ),
    (
        re.compile(r"biegłość zawodow\w*", re.I),
        "C1",
    ),
    (
        re.compile(r"full professional proficiency|professional proficiency", re.I),
        "C1",
    ),
    (re.compile(r"fluent|advanced|zaawansowan\w*|biegle", re.I), "C1"),
    (
        re.compile(r"upper intermediate|intermediate|średnio zaawansowan\w*", re.I),
        "B2",
    ),
    (re.compile(r"elementary|basic|podstawow\w*", re.I), "A2"),
    (re.compile(r"beginner|początkuj\w*", re.I), "A1"),
)

# Explicit bilingual equivalents cover common Polish CV/JD wording. Product and
# platform names stay literal; these groups cover concepts that have a natural
# Polish label even when an extractor or ATS query uses English.
_SKILL_EQUIVALENTS: tuple[tuple[str, ...], ...] = (
    (
        "work organization",
        "work organisation",
        "organization of work",
        "organisation of work",
        "good work organization",
        "good work organisation",
        "organizacja pracy",
        "dobra organizacja pracy",
    ),
    (
        "analytical thinking",
        "logical thinking",
        "logical and analytical thinking",
        "analytical approach",
        "logical and analytical approach",
        "analityczne myślenie",
        "logiczne myślenie",
        "logiczne i analityczne myślenie",
        "analityczne podejście",
        "logiczne i analityczne podejście",
    ),
    (
        "microsoft 365",
        "office 365",
        "microsoft office 365",
        "office suite 365",
        "pakiet microsoft 365",
        "pakiet office 365",
        "pakietu 365 office",
        "obsługa pakietu 365 office",
        # Office 365 / Microsoft 365 includes Excel. This alias recognizes
        # suite exposure for ATS matching, without implying advanced proficiency.
        "excel",
        "microsoft excel",
        "arkusz kalkulacyjny excel",
    ),
    (
        "basic programming in any language",
        "basic programming skills in any programming language",
        "basic programming skills",
        "podstawy programowania",
        "podstawowa znajomość programowania",
        "podstawowe umiejętności programowania",
    ),
    (
        "willingness to learn",
        "willingness to learn new technologies and languages",
        "willingness to learn it procedures",
        "willingness to learn, develop and experiment",
        "openness to learning",
        "gotowość do nauki",
        "gotowość do nauki i rozwoju",
        "otwartość na naukę",
        "chęć nauki",
        "chęć nauki i rozwoju",
        "gotowość do poznawania nowych technologii",
        "chęć poznawania nowych technologii i języków",
        "gotowość do nauki, rozwoju i eksperymentowania",
    ),
    (
        "mentorship",
        "mentoring",
        "mentorship program",
        "mentoring program",
        "wsparcie mentorskie",
        "opieka mentora",
        "program mentoringowy",
    ),
    (
        "internship",
        "internships",
        "internship experience",
        "staż",
        "staże",
        "praktyka zawodowa",
        "praktyki zawodowe",
        "doświadczenie stażowe",
    ),
    (
        "customer service",
        "customer support",
        "client service",
        "obsługa klienta",
        "wsparcie klienta",
        "obsługa klientów",
    ),
    (
        "communication skills",
        "interpersonal skills",
        "umiejętności komunikacyjne",
        "zdolności komunikacyjne",
        "umiejętności interpersonalne",
    ),
    (
        "teamwork",
        "team collaboration",
        "working in a team",
        "praca zespołowa",
        "współpraca zespołowa",
        "współpraca w zespole",
    ),
    (
        "troubleshooting",
        "problem solving",
        "problem-solving",
        "diagnosing and resolving technical problems",
        "diagnozowanie i rozwiązywanie problemów",
        "diagnozowanie i rozwiązywanie problemów technicznych",
        "rozwiązywanie problemów technicznych",
    ),
    (
        "technical support",
        "it support",
        "help desk",
        "helpdesk",
        "wsparcie techniczne",
        "wsparcie informatyczne",
        "pomoc techniczna",
        "pomoc informatyczna",
    ),
    (
        "computer hardware",
        "computer construction",
        "computer assembly",
        "knowledge of computer construction",
        "hardware knowledge",
        "budowa komputera",
        "znajomość budowy komputera",
        "sprzęt komputerowy",
        "montaż komputerów",
    ),
    (
        "network configuration",
        "network setup",
        "configuration of computer networks",
        "konfiguracja sieci komputerowych",
        "konfiguracja sieci",
        "podstawy konfiguracji sieci",
    ),
    (
        "prioritization",
        "setting priorities",
        "time management",
        "ustalanie priorytetów",
        "organizacja pracy i ustalanie priorytetów",
        "zarządzanie czasem",
    ),
    (
        "office suite",
        "microsoft office",
        "ms office",
        "pakiet microsoft office",
        "pakiet ms office",
        "pakiet biurowy microsoft office",
    ),
)


def _fold_phrase(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return re.sub(r"[^\w]+", " ", without_marks, flags=re.UNICODE).strip()


_FOLDED_SKILL_EQUIVALENTS = tuple(
    frozenset(_fold_phrase(alias) for alias in group) for group in _SKILL_EQUIVALENTS
)


def skill_phrase_matches(term: str, text: str) -> bool:
    """Match a literal skill or a curated Polish/English equivalent."""
    if keyword_in_text(term, text):
        return True
    folded_term = _fold_phrase(term)
    if not folded_term:
        return False
    matching_group = next(
        (
            group
            for group in _FOLDED_SKILL_EQUIVALENTS
            if any(f" {alias} " in f" {folded_term} " for alias in group)
        ),
        None,
    )
    if matching_group is None:
        return False
    folded_text = f" {_fold_phrase(text)} "
    return any(f" {alias} " in folded_text for alias in matching_group)


def _language_key(text: str) -> str | None:
    for key, pattern in _LANGUAGE_PATTERNS.items():
        if pattern.search(text):
            return key
    return None


def _proficiency_level(text: str) -> str | None:
    cefr = _CEFR_PATTERN.search(text)
    if cefr:
        return f"{cefr.group(1).upper()}{cefr.group(2)}"
    return next(
        (level for pattern, level in _PROFICIENCY_LEVELS if pattern.search(text)),
        None,
    )


def _language_requirement(term: str) -> tuple[str, str | None] | None:
    language = _language_key(term)
    if language is None:
        return None
    return language, _proficiency_level(term)


def _language_entries(resume: dict[str, Any]) -> list[str]:
    additional = resume.get("additional")
    languages = additional.get("languages") if isinstance(additional, dict) else []
    return [value for value in languages or [] if isinstance(value, str)]


def _matches_language_requirement(term: str, resume: dict[str, Any]) -> bool:
    requirement = _language_requirement(term)
    if requirement is None:
        return False
    required_language, required_level = requirement
    for entry in _language_entries(resume):
        if _language_key(entry) != required_language:
            continue
        if required_level is None:
            return True
        candidate_level = _proficiency_level(entry)
        if (
            candidate_level
            and _CEFR_ORDER[candidate_level] >= _CEFR_ORDER[required_level]
        ):
            return True
    return False


def ats_term_matches(term: str, resume_text: str, resume: dict[str, Any]) -> bool:
    """Match literal, bilingual equivalent, or sufficient language proficiency."""
    return skill_phrase_matches(term, resume_text) or _matches_language_requirement(
        term, resume
    )
