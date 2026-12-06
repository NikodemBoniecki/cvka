"""Writing-quality rules, language detection, scoring and rewrite fact checks."""

import re
import unicodedata
from collections.abc import Iterable, Iterator
from typing import Any

from app.prompts.refinement import AI_PHRASE_BLACKLIST
from app.schemas.writing import KeywordCoverage, WritingFinding, WritingReport
from app.services.resume_preservation import _novel_numbers
from app.services.text_match import keyword_in_text

EM_DASH_RE = re.compile(r"[—–]|(?<![\w-])-{2,3}(?![\w-])|(?<=\w)-{2,3}(?=\w)")

# Openers that describe proximity to work instead of the work itself.
WEAK_OPENERS: tuple[str, ...] = (
    "responsible for",
    "helped with",
    "helped to",
    "helped",
    "assisted with",
    "assisted in",
    "assisted",
    "involved in",
    "participated in",
    "worked on",
    "tasked with",
    "duties included",
    "in charge of",
)
_WEAK_OPENER_RE = re.compile(
    r"^\W*(?:" + "|".join(re.escape(o) for o in WEAK_OPENERS) + r")\b",
    re.IGNORECASE,
)
_POLISH_PURPOSE_OPENER_RE = re.compile(
    r"^\W*(?:aby|żeby|w\s+celu|po\s+to\s*,?\s*(?:aby|żeby|by))\b",
    re.IGNORECASE,
)
_POLISH_WEAK_OPENER_RE = re.compile(
    r"^\W*(?:"
    r"odpowiedzialn\w*\s+za|"
    r"pomoc\s+(?:w|przy)|"
    r"wsparcie\s+(?:w|przy)|"
    r"wspieranie|"
    r"udzia\w*\s+w|"
    r"uczestnictw\w*\s+w|"
    r"zajmowan\w*\s+się|"
    r"wykonywan\w*|"
    r"prac[aeęy]?\s+nad|"
    r"do\s+moich\s+obowiązków\s+należa\w*|"
    r"(?:pomagał|pomagałam|pomagali|wspierał|wspierałam|wspierali)\w*\s+(?:w|przy)"
    r")\b",
    re.IGNORECASE,
)
_FIRST_PERSON_RE = re.compile(r"\bI\b|\b(?i:me|my|mine|myself)\b")
_AI_PHRASES = sorted(
    (p for p in AI_PHRASE_BLACKLIST if re.search(r"[a-z]", p)), key=len, reverse=True
)
_LONG_BULLET_WORDS = 35
_SUMMARY_MIN_WORDS = 25
_SUMMARY_MAX_WORDS = 75

_HARD_PENALTY = 40
_SOFT_PENALTY = 10

# Fact tokens: tool-like tokens (C++, Node.js, CI/CD, S3), acronyms and
# capitalized words that do not start a sentence (names, products).
_WORD_RE = re.compile(r"[^\W_][\w+#./&-]*", re.UNICODE)
_NON_WORD_RUN_RE = re.compile(r"\W*")
_SENTENCE_BREAK_RE = re.compile(r"[.!?;:]\s|\n")
_PL_DIACRITICS_RE = re.compile(r"[ąćęłńóśźż]", re.IGNORECASE)
_PL_LANGUAGE_HINTS = {
    "oraz",
    "dla",
    "przy",
    "przez",
    "wsparcie",
    "wdrożenie",
    "wdrożenia",
    "zarządzanie",
    "tworzenie",
    "doświadczenie",
    "umiejętności",
    "wykształcenie",
    "odpowiedzialny",
    "odpowiedzialna",
    "prowadziłem",
    "prowadziłam",
    "obsługa",
    "koordynowałem",
    "koordynowałam",
    "zajęcia",
    "pracowałem",
    "pracowałam",
    "rozwijałem",
    "rozwijałam",
    "projektowanie",
    "sprzedaż",
    "języka",
}
_EN_LANGUAGE_HINTS = {
    "the",
    "and",
    "with",
    "for",
    "managed",
    "developed",
    "implemented",
    "built",
    "led",
    "using",
    "experience",
    "skills",
    "responsible",
    "engineer",
    "worked",
    "created",
    "designed",
    "delivered",
    "support",
    "team",
    "project",
    "education",
}
_POLISH_AI_PHRASE_RES = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"dynamiczn\w*(?:\s+(?:środowisk\w*|zespoł\w*))?",
        r"innowacyjn\w*\s+rozwiązan\w*",
        r"zorientowan\w*\s+na\s+(?:wynik\w*|cel\w*)",
        r"synergi\w*",
        r"kluczow\w*\s+gracz\w*",
        r"myśleni\w*\s+poza\s+schemat\w*",
        r"kreatywn\w*\s+(?:i\s+)?dynamiczn\w*",
        r"szukam\s+nowych\s+wyzwań",
    )
)
_PL_FIRST_PERSON_PAST_RE = re.compile(
    r"\b[\wąćęłńóśźż]+(?:łem|łam|liśmy|łyśmy)\b", re.IGNORECASE
)
_PL_PERSONAL_PRESENT_OPEN_RE = re.compile(
    r"^\W*[\wąćęłńóśźż]+(?:uję|am|ę)\b", re.IGNORECASE
)
_PL_NOMINAL_OPEN_RE = re.compile(
    r"^\W*[\wąćęłńóśźż]+(?:anie|enie|owanie|acja)\b",
    re.IGNORECASE,
)
_EN_IRREGULAR_ACTION_OPENERS = frozenset(
    {
        "built",
        "led",
        "ran",
        "wrote",
        "drove",
        "grew",
        "took",
        "made",
        "won",
        "sent",
        "set",
        "cut",
        "oversaw",
        "held",
        "kept",
        "brought",
        "taught",
        "sold",
        "spoke",
        "found",
    }
)


def _is_bullet(styles: Any, index: int) -> bool:
    if not isinstance(styles, list) or index >= len(styles):
        return True
    return styles[index] != "plain"


def iter_writing_units(data: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """Yield (path, text) for the summary and all work/project description rows."""
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip():
        yield "summary", summary
    for section in ("workExperience", "personalProjects"):
        entries = data.get(section)
        if not isinstance(entries, list):
            continue
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            rows = entry.get("description")
            if not isinstance(rows, list):
                continue
            for j, row in enumerate(rows):
                if isinstance(row, str) and row.strip():
                    yield f"{section}[{i}].description[{j}]", row


def prioritized_writing_units(data: dict[str, Any]) -> list[tuple[str, str]]:
    """Order writing units by summary, recent roles, remaining roles, projects."""
    units = dict(iter_writing_units(data))
    ordered_paths = ["summary"] if "summary" in units else []
    experiences = data.get("workExperience")
    experiences = experiences if isinstance(experiences, list) else []

    def recency(index: int) -> tuple[int, int, int]:
        entry = experiences[index]
        years = str(entry.get("years") or "") if isinstance(entry, dict) else ""
        parsed_years = [
            int(year) for year in re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", years)
        ]
        current = bool(
            re.search(
                r"\b(?:present|current|now|obecnie|aktualnie|teraz|nadal|do dziś)\b",
                years,
                re.IGNORECASE,
            )
        )
        return (int(current), max(parsed_years, default=0), -index)

    recent_indices = sorted(range(len(experiences)), key=recency, reverse=True)[:2]
    role_paths: dict[int, list[str]] = {}
    for index in range(len(experiences)):
        prefix = f"workExperience[{index}].description["
        role_paths[index] = [path for path in units if path.startswith(prefix)]
    for row_index in range(
        max((len(role_paths[index]) for index in recent_indices), default=0)
    ):
        for index in recent_indices:
            if row_index < len(role_paths[index]):
                ordered_paths.append(role_paths[index][row_index])
    for index in range(len(experiences)):
        if index not in recent_indices:
            ordered_paths.extend(role_paths[index])
    ordered_paths.extend(path for path in units if path.startswith("personalProjects["))
    ordered_paths.extend(path for path in units if path not in ordered_paths)
    return [(path, units[path]) for path in ordered_paths]


def _ascii_fold(text: str) -> str:
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


_PL_LANGUAGE_HINTS_FOLDED = {_ascii_fold(word) for word in _PL_LANGUAGE_HINTS}


def detect_resume_language(data: dict[str, Any], fallback: str = "en") -> str:
    """Detect Polish or English from resume text; use the configured language on ties."""
    sample = " ".join(text for _, text in iter_writing_units(data))
    if len(sample.strip()) < 30:
        return fallback
    words = re.findall(r"[a-ząćęłńóśźż]+", sample.casefold())
    folded_words = [_ascii_fold(word) for word in words]
    polish_hits = sum(
        word in _PL_LANGUAGE_HINTS or folded in _PL_LANGUAGE_HINTS_FOLDED
        for word, folded in zip(words, folded_words)
    )
    english_hits = sum(word in _EN_LANGUAGE_HINTS for word in words)
    polish_hits += 2 * len(_PL_DIACRITICS_RE.findall(sample))
    if polish_hits > english_hits:
        return "pl"
    if english_hits > polish_hits:
        return "en"
    return fallback


def path_for_original(data: dict[str, Any], original: Any, fallback: str) -> str:
    """The path of the one line whose text is ``original``, else ``fallback``.

    Models copy a line's text reliably but sometimes shift its index, so an
    exact, unique text match is the better address for a rewrite.
    """
    if not isinstance(original, str) or not original.strip():
        return fallback
    key = " ".join(original.split()).casefold()
    matches = [
        path
        for path, text in iter_writing_units(data)
        if " ".join(text.split()).casefold() == key
    ]
    return matches[0] if len(matches) == 1 else fallback


def _excerpt(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _first_word(text: str) -> str:
    match = _WORD_RE.search(text)
    return match.group(0).casefold() if match else ""


def _entry_key(path: str) -> str:
    return path.split(".description", 1)[0]


def _is_bullet_path(data: dict[str, Any], path: str) -> bool:
    match = re.fullmatch(
        r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
        path,
    )
    if not match:
        return False
    section, entry_index, row_index = match.groups()
    entries = data.get(section)
    if not isinstance(entries, list) or int(entry_index) >= len(entries):
        return False
    entry = entries[int(entry_index)]
    if not isinstance(entry, dict):
        return False
    return _is_bullet(entry.get("descriptionStyles"), int(row_index))


def _polish_voice(text: str) -> str | None:
    first = text.strip().split(maxsplit=1)[0] if text.strip() else ""
    if _PL_FIRST_PERSON_PAST_RE.search(text) or _PL_PERSONAL_PRESENT_OPEN_RE.match(
        text
    ):
        return "personal"
    if _PL_NOMINAL_OPEN_RE.match(first):
        return "nominal"
    return None


def _is_action_opener(text: str, *, english: bool, polish: bool) -> bool:
    """Avoid treating repeated noun phrases as duplicated opening verbs."""
    word = _first_word(text)
    if not word:
        return False
    if polish:
        return bool(
            _PL_FIRST_PERSON_PAST_RE.match(word)
            or _PL_PERSONAL_PRESENT_OPEN_RE.match(word)
        )
    if english:
        return word in _EN_IRREGULAR_ACTION_OPENERS or word.endswith("ed")
    return False


def _summary_sentence_count(text: str) -> int:
    return len([part for part in re.split(r"[.!?]+", text) if part.strip()])


def check_writing(data: dict[str, Any], language: str = "en") -> list[WritingFinding]:
    """Return the rule findings for every writing unit of ``data``."""
    english = language.startswith("en")
    polish = language.startswith("pl")
    supported_rules = english or polish
    findings: list[WritingFinding] = []
    openers: dict[str, dict[str, list[str]]] = {}
    voices: list[tuple[str, str]] = []
    for path, text in iter_writing_units(data):
        excerpt = _excerpt(text)

        def add(rule: str, severity: str) -> None:
            findings.append(
                WritingFinding(path=path, rule=rule, severity=severity, excerpt=excerpt)
            )

        if EM_DASH_RE.search(text):
            add("em_dash", "hard")
        is_summary = path == "summary"
        is_bullet = _is_bullet_path(data, path)
        if (
            not is_summary
            and polish
            and (
                _POLISH_PURPOSE_OPENER_RE.search(text)
                or _POLISH_WEAK_OPENER_RE.search(text)
            )
        ):
            add("weak_opener", "hard")
        if not is_summary and english and _WEAK_OPENER_RE.search(text):
            add("weak_opener", "hard")
        if english and _FIRST_PERSON_RE.search(text):
            add("first_person", "soft")
        lowered = text.casefold()
        if (
            english and any(keyword_in_text(phrase, lowered) for phrase in _AI_PHRASES)
        ) or (
            polish and any(pattern.search(text) for pattern in _POLISH_AI_PHRASE_RES)
        ):
            add("ai_phrase", "soft")
        if is_bullet and supported_rules and len(text.split()) > _LONG_BULLET_WORDS:
            add("long_bullet", "soft")
        if polish and not is_summary:
            voice = _polish_voice(text)
            if voice:
                voices.append((path, voice))
        if (
            is_bullet
            and path.startswith("workExperience[")
            and supported_rules
            and _is_action_opener(text, english=english, polish=polish)
        ):
            word = _first_word(text)
            if word:
                openers.setdefault(_entry_key(path), {}).setdefault(word, []).append(
                    path
                )
        elif is_summary and supported_rules:
            word_count = len(text.split())
            if not _SUMMARY_MIN_WORDS <= word_count <= _SUMMARY_MAX_WORDS:
                add("summary_length", "soft")
            if not 2 <= _summary_sentence_count(text) <= 4:
                add("summary_sentences", "soft")

    texts = dict(iter_writing_units(data))
    for by_word in openers.values():
        for paths in by_word.values():
            for path in paths[1:]:
                findings.append(
                    WritingFinding(
                        path=path,
                        rule="duplicate_opener",
                        severity="soft",
                        excerpt=_excerpt(texts.get(path, "")),
                    )
                )
    if polish and voices:
        counts = {
            voice: sum(candidate == voice for _, candidate in voices)
            for voice in {v for _, v in voices}
        }
        if len(counts) > 1:
            dominant = (
                "personal"
                if counts.get("personal", 0) >= counts.get("nominal", 0)
                else "nominal"
            )
            texts = dict(iter_writing_units(data))
            for path, voice in voices:
                if voice != dominant:
                    findings.append(
                        WritingFinding(
                            path=path,
                            rule="mixed_voice",
                            severity="soft",
                            excerpt=_excerpt(texts.get(path, "")),
                        )
                    )
    return findings


def _score_for_paths(paths: list[str], findings: list[WritingFinding]) -> int | None:
    if not paths:
        return None
    penalties = dict.fromkeys(paths, 0)
    findings_by_path: dict[str, list[WritingFinding]] = {}
    for finding in findings:
        if finding.path in penalties:
            findings_by_path.setdefault(finding.path, []).append(finding)
    for finding in findings:
        if finding.path not in penalties:
            continue
        if finding.rule == "no_outcome":
            # The AI critic adds a small penalty only when deterministic rules
            # have not already penalized that line.
            if any(
                other.rule != "no_outcome" for other in findings_by_path[finding.path]
            ):
                continue
            penalties[finding.path] += 8
            continue
        if finding.severity == "hard":
            penalties[finding.path] += _HARD_PENALTY
        else:
            penalties[finding.path] += _SOFT_PENALTY
    total = sum(max(0, 100 - penalty) for penalty in penalties.values())
    return round(total / len(paths))


def writing_score(data: dict[str, Any], findings: list[WritingFinding]) -> int | None:
    """Mean per-unit score, 0 to 100. ``None`` when there is nothing to score."""
    return _score_for_paths([path for path, _ in iter_writing_units(data)], findings)


def writing_score_dimensions(
    data: dict[str, Any], findings: list[WritingFinding]
) -> dict[str, int | None]:
    """Return separate deterministic scores for style, specificity and concision."""
    units = [path for path, _ in iter_writing_units(data)]
    groups = {
        "style": {
            "em_dash",
            "weak_opener",
            "first_person",
            "ai_phrase",
            "repeated_opener",
            "duplicate_opener",
            "contextual_fluff",
            "mixed_voice",
        },
        "specificity": {
            "no_outcome",
            "unsupported_summary_claim",
            "unclear_ownership",
        },
        "concision": {
            "long_bullet",
            "summary_length",
            "summary_sentences",
            "split_recommended",
        },
    }
    return {
        name: _score_for_paths(
            units,
            [finding for finding in findings if finding.rule in rules],
        )
        for name, rules in groups.items()
    }


def writing_report(
    data: dict[str, Any],
    language: str = "en",
    job_keywords: list[str] | None = None,
) -> WritingReport:
    """Rule findings and score for ``data``, with no critic notes."""
    findings = check_writing(data, language)
    return WritingReport(
        score=writing_score(data, findings),
        findings=findings,
        score_dimensions=writing_score_dimensions(data, findings),
        keyword_coverage=keyword_coverage(data, job_keywords),
    )


def hard_paths(findings: Iterable[WritingFinding]) -> list[str]:
    """Paths with at least one hard finding, in first-seen order."""
    return list(dict.fromkeys(f.path for f in findings if f.severity == "hard").keys())


def _starts_sentence(prefix: str) -> bool:
    """True when the text before a word ends at a sentence start.

    That is: only non-word characters follow the start of the string, a newline,
    or sentence punctuation plus whitespace. All of those are non-word
    characters, so only the trailing non-word run needs checking. Matching it on
    the reversed text keeps this linear.
    """
    run = _NON_WORD_RUN_RE.match(prefix[::-1])
    tail_length = run.end() if run else 0
    if tail_length == len(prefix):
        return True
    return _SENTENCE_BREAK_RE.search(prefix[len(prefix) - tail_length :]) is not None


def _fact_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for match in _WORD_RE.finditer(text):
        token = match.group(0).rstrip(".-/")
        if len(token) < 2:
            continue
        if token.isdigit():
            # Numeric claims are compared after normalization separately;
            # treating grouped digits as name/tool tokens rejects 10 000 vs
            # 10000 even though they express the same value.
            continue
        acronym_core = token.split("-", 1)[0]
        tool_like = bool(re.search(r"[\d+#]|\w[./]\w", token))
        acronym = acronym_core.isupper() and any(c.isalpha() for c in acronym_core)
        capitalized = token[0].isupper() and not _starts_sentence(text[: match.start()])
        if tool_like or acronym or capitalized:
            tokens.add(token.casefold())
    return tokens


def _word_set(text: str) -> set[str]:
    return {m.group(0).rstrip(".-/").casefold() for m in _WORD_RE.finditer(text)}


_POLISH_CASE_ENDINGS = (
    "owie",
    "ami",
    "ach",
    "ego",
    "emu",
    "om",
    "ów",
    "em",
    "ie",
    "ą",
    "ę",
    "a",
    "y",
    "i",
    "u",
)


def _fact_forms(token: str) -> set[str]:
    """Conservative token forms for common Polish case endings and hyphenated forms."""
    token = token.casefold().strip(".-/")
    forms = {token}
    if "-" in token:
        head = token.split("-", 1)[0]
        if len(head) >= 3:
            forms.add(head)
    for ending in _POLISH_CASE_ENDINGS:
        if token.endswith(ending) and len(token) - len(ending) >= 4:
            forms.add(token[: -len(ending)])
    return forms


def _has_fact_form(token: str, words: set[str]) -> bool:
    forms = _fact_forms(token)
    return any(forms.intersection(_fact_forms(word)) for word in words)


def _contains_fact_phrase(term: str, text: str) -> bool:
    expected = [
        match.group(0).strip(".-/").casefold() for match in _WORD_RE.finditer(term)
    ]
    actual = [
        match.group(0).strip(".-/").casefold() for match in _WORD_RE.finditer(text)
    ]
    if not expected or len(expected) > len(actual):
        return False
    return any(
        all(
            _has_fact_form(word, {actual[index + offset]})
            for offset, word in enumerate(expected)
        )
        for index in range(len(actual) - len(expected) + 1)
    )


def keyword_coverage(
    data: dict[str, Any], keywords: list[str] | None
) -> KeywordCoverage | None:
    """Check optional job keywords against resume prose, skills and education."""
    terms = list(
        dict.fromkeys(
            keyword.strip()
            for keyword in keywords or []
            if isinstance(keyword, str) and keyword.strip()
        )
    )[:100]
    if not terms:
        return None
    text_parts = [value for _, value in iter_writing_units(data)]
    additional = data.get("additional")
    if isinstance(additional, dict):
        for key in ("technicalSkills", "languages", "certificationsTraining", "awards"):
            values = additional.get(key)
            if isinstance(values, list):
                text_parts.extend(value for value in values if isinstance(value, str))
    education = data.get("education")
    if isinstance(education, list):
        for entry in education:
            if isinstance(entry, dict):
                text_parts.extend(
                    value
                    for key in ("institution", "degree", "description")
                    if isinstance((value := entry.get(key)), str)
                )
    text = " ".join(text_parts)
    matched, missing = [], []
    for term in terms:
        (matched if _contains_fact_phrase(term, text) else missing).append(term)
    return KeywordCoverage(
        score=round(len(matched) / len(terms) * 100),
        matched_keywords=matched,
        missing_keywords=missing,
    )


def fact_violations(
    before: str,
    after: str,
    *,
    known_terms: Iterable[str] = (),
    allowed_additions: Iterable[str] = (),
) -> list[str]:
    """Return why ``after`` is not a faithful rewrite of ``before``.

    A rewrite keeps every number, name, tool and known skill of the original
    and adds none, except the terms in ``allowed_additions``. An empty list
    means the rewrite is safe to apply.
    """
    violations: list[str] = []
    if _novel_numbers(before, after):
        violations.append("added_number")
    if _novel_numbers(after, before):
        violations.append("dropped_number")

    allowed = [term for term in allowed_additions if term.strip()]
    allowed_words: set[str] = set()
    for term in allowed:
        allowed_words |= _word_set(term)

    before_words = _word_set(before)
    after_words = _word_set(after)
    dropped = {t for t in _fact_tokens(before) if not _has_fact_form(t, after_words)}
    added = {
        t
        for t in _fact_tokens(after)
        if not _has_fact_form(t, before_words) and not _has_fact_form(t, allowed_words)
    }
    if dropped:
        violations.append("dropped_term:" + ",".join(sorted(dropped)))
    if added:
        violations.append("added_term:" + ",".join(sorted(added)))

    for term in known_terms:
        if not isinstance(term, str) or not term.strip():
            continue
        in_before = _contains_fact_phrase(term, before)
        in_after = _contains_fact_phrase(term, after)
        if in_before and not in_after:
            violations.append(f"dropped_skill:{term}")
        elif (
            in_after
            and not in_before
            and not any(
                _contains_fact_phrase(term, allowed_term) for allowed_term in allowed
            )
        ):
            violations.append(f"added_skill:{term}")
    return list(dict.fromkeys(violations))


def scrub_em_dashes(text: str) -> str:
    """Replace em dashes and double hyphens with a comma."""
    cleaned = EM_DASH_RE.sub(", ", text)
    cleaned = re.sub(r"(?<!\s)\s+,", ",", cleaned)
    cleaned = re.sub(r",\s*,", ",", cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()
