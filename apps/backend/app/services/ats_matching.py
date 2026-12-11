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
        "business client service",
        "business customer service",
        "serving business clients",
        "obsługa klienta biznesowego",
        "obsługa klientów biznesowych",
        "obsługę klienta biznesowego",
        "obsługę klientów biznesowych",
        "umiejętność pracy z klientem biznesowym",
        "umiejętność pracy z klientami biznesowymi",
        "obsługiwałem klientów biznesowych",
        "obsługiwałam klientów biznesowych",
        "obsługiwałem klienta biznesowego",
        "obsługiwałam klienta biznesowego",
    ),
    (
        "communication skills",
        "interpersonal skills",
        "umiejętności komunikacyjne",
        "komunikacja",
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
        "rozwiązywanie problemów",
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
        "effective time management",
        "managing one's own time",
        "ustalanie priorytetów",
        "organizacja pracy i ustalanie priorytetów",
        "zarządzanie czasem",
        "efektywne zarządzanie czasem",
        "zarządzanie własnym czasem",
        "efektywne zarządzanie własnym czasem",
    ),
    (
        "independent work",
        "working independently",
        "self-reliance",
        "self-discipline",
        "independence and discipline",
        "samodzielność",
        "samodyscyplina",
        "samodzielność i dyscyplina",
        "samodzielna praca",
        "praca samodzielna",
        "samodzielnie",
    ),
    (
        "office suite",
        "microsoft office",
        "ms office",
        "pakiet microsoft office",
        "pakiet ms office",
        "pakiet biurowy microsoft office",
    ),
    (
        "user guidance and support",
        "user instruction and support",
        "user support",
        "instruction and support for users",
        "instruktaż i wsparcie użytkowników",
        "instruktaż użytkowników",
        "instruktaż pracowników",
        "instruowanie pracowników",
        "szkolenie pracowników z systemów",
        "wdrażanie pracowników w systemy",
        "wsparcie użytkowników systemów",
    ),
    (
        "software installation and configuration",
        "installing and configuring software",
        "software deployment",
        "software implementation",
        "wdrażanie oprogramowania",
        "konfiguracja oprogramowania",
        "wdrożenie systemu",
        "wdrożyłem system",
        "wdrożyłam system",
    ),
    (
        "it solution development and improvement",
        "developing and improving it solutions",
        "technology improvements",
        "usprawnianie rozwiązań it",
        "rozwijanie i usprawnianie rozwiązań it",
        "wdrażałem usprawnienia",
        "wdrażałam usprawnienia",
    ),
    (
        "documentation and operational reporting",
        "operational documentation",
        "dokumentacja operacyjna",
        "raportowanie operacyjne",
        "prowadzenie dokumentacji",
        "prowadziłem dokumentację",
        "prowadziłam dokumentację",
        "dokumentowanie pracy",
    ),
    (
        "working according to procedures and reporting",
        "following procedures and reporting",
        "procedural compliance",
        "praca zgodnie z procedurami",
        "przestrzeganie procedur",
        "procedury i raportowanie",
        "raportowanie zgodnie z procedurami",
    ),
)


def _fold_phrase(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return re.sub(r"[^\w]+", " ", without_marks, flags=re.UNICODE).strip()


def _token_variant_matches(query: str, candidate: str) -> bool:
    """Match a token with a small inflectional ending change, without a lexicon."""
    if query == candidate:
        return True
    # Polish case and verb endings can change more than the final two letters.
    # Require a substantial shared stem so short tool names remain literal.
    polish_endings = (
        "owaniami",
        "owaniach",
        "owaniem",
        "owania",
        "owanie",
        "owaliśmy",
        "owałam",
        "owałem",
        "owali",
        "owała",
        "ował",
        "eniami",
        "eniem",
        "enia",
        "enie",
        "anych",
        "aniem",
        "ami",
        "ach",
        "ego",
        "emu",
        "owej",
        "owym",
        "enie",
        "ami",
        "ów",
        "om",
        "ie",
        "em",
        "ą",
        "ę",
        "y",
        "a",
        "u",
    )

    def polish_root(token: str) -> str:
        for ending in polish_endings:
            if token.endswith(ending) and len(token) - len(ending) >= 5:
                return token[: -len(ending)]
        return token

    if polish_root(query) == polish_root(candidate) and len(query) >= 6:
        return True
    common = 0
    for left, right in zip(query, candidate):
        if left != right:
            break
        common += 1
    shorter_length = min(len(query), len(candidate))
    if common < 4 or shorter_length - common > 2:
        return False
    if common == shorter_length:
        longer = query if len(query) > len(candidate) else candidate
        added_suffix = longer[shorter_length:]
        return len(added_suffix) == 1 and added_suffix in "aeiouys"
    return True


def _inflected_phrase_matches(term: str, text: str) -> bool:
    """Match all query words across simple grammatical ending variations."""
    query_tokens = _fold_phrase(term).split()
    text_tokens = _fold_phrase(text).split()
    if not query_tokens:
        return False
    unmatched = list(text_tokens)
    for query_token in query_tokens:
        match_index = next(
            (
                index
                for index, candidate in enumerate(unmatched)
                if _token_variant_matches(query_token, candidate)
            ),
            None,
        )
        if match_index is None:
            return False
        unmatched.pop(match_index)
    return True


def inflected_phrase_matches(term: str, text: str) -> bool:
    """Match a phrase by token forms, without adding semantic synonyms."""
    return _inflected_phrase_matches(term, text)


_FOLDED_SKILL_EQUIVALENTS = tuple(
    frozenset(_fold_phrase(alias) for alias in group) for group in _SKILL_EQUIVALENTS
)


def skill_phrase_matches(term: str, text: str) -> bool:
    """Match a literal, a grammatical variant, or a curated equivalent."""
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
        return _inflected_phrase_matches(term, text)
    folded_text = f" {_fold_phrase(text)} "
    return any(f" {alias} " in folded_text for alias in matching_group) or (
        _inflected_phrase_matches(term, text)
    )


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
    """Match literal terms, bilingual equivalents, alternatives, or proficiency."""
    word_alternatives = re.split(r"\s+(?:lub|or)\s+", term, flags=re.I)
    if len(word_alternatives) > 1:
        variants = [
            re.sub(
                r"^(?:doświadczenie\s+w|experience\s+(?:in|with))\s+",
                "",
                alternative.strip(),
                flags=re.I,
            )
            for alternative in word_alternatives
        ]
        if any(
            len(variant) >= 2 and skill_phrase_matches(variant, resume_text)
            for variant in variants
        ):
            return True
    slash_alternatives = re.findall(r"([\w.+#-]+)\s*/\s*([\w.+#-]+)", term)
    if slash_alternatives and any(
        skill_phrase_matches(part, resume_text)
        for pair in slash_alternatives
        for part in pair
    ):
        return True
    return skill_phrase_matches(term, resume_text) or _matches_language_requirement(
        term, resume
    )


def ats_term_matches_with_bridges(
    term: str,
    resume_text: str,
    resume: dict[str, Any],
    job_keywords: dict[str, Any],
) -> bool:
    """Count a semantic match only when its quoted source action is still visible."""
    if ats_term_matches(term, resume_text, resume):
        return True
    for bridge in job_keywords.get("semantic_bridges") or []:
        if not isinstance(bridge, dict):
            continue
        phrase = bridge.get("offer_phrase")
        evidence = bridge.get("verified_cv_evidence")
        if not (
            isinstance(phrase, str)
            and phrase.casefold() == term.casefold()
            and isinstance(evidence, str)
            and evidence.strip()
        ):
            continue
        section = bridge.get("section")
        entry_id = bridge.get("entry_id")
        entry_text = ""
        if isinstance(section, str) and entry_id is not None:
            if section.startswith("customSections."):
                custom = (resume.get("customSections") or {}).get(
                    section.partition(".")[2]
                )
                entries = custom.get("items") if isinstance(custom, dict) else None
            else:
                entries = resume.get(section)
            if isinstance(entries, list):
                texts: list[str] = []
                for entry in entries:
                    if not isinstance(entry, dict) or str(entry.get("id")) != str(
                        entry_id
                    ):
                        continue
                    description = entry.get("description")
                    rows = (
                        description if isinstance(description, list) else [description]
                    )
                    texts.extend(row for row in rows if isinstance(row, str))
                entry_text = " ".join(texts)
            elif not resume:
                entry_text = resume_text
        elif section == "summary":
            entry_text = str(resume.get("summary") or "")
        else:
            entry_text = resume_text
        if not entry_text:
            continue
        evidence_tokens = {
            token for token in _fold_phrase(evidence).split() if len(token) >= 5
        }
        candidate_tokens = _fold_phrase(entry_text).split()
        if keyword_in_text(evidence, entry_text) or any(
            _token_variant_matches(source_token, candidate_token)
            for source_token in evidence_tokens
            for candidate_token in candidate_tokens
        ):
            return True
    return False
