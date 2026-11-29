"""Import public job offers from supported Polish job portals."""

import json
import logging
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit

import httpx

from app.ai_limits import MAX_JOB_CHARACTERS

logger = logging.getLogger(__name__)

_PORTAL_PATHS = {
    "pracuj.pl": ("/praca/",),
    "olx.pl": ("/oferta/praca/",),
    "nofluffjobs.com": ("/pl/job/", "/job/"),
    "justjoin.it": ("/job-offer/", "/job-offers/"),
    "rocketjobs.pl": ("/oferta-pracy/",),
}
_ALLOWED_HOSTS = {
    host for domain in _PORTAL_PATHS for host in (domain, f"www.{domain}")
}
_MAX_PAGE_BYTES = 3_000_000
_MAX_REDIRECTS = 4
_BLOCKED_TAGS = {"script", "style", "noscript", "svg", "iframe"}
_BLOCK_TAGS = {"br", "div", "p", "li", "section", "article", "h1", "h2", "h3"}


class JobImportError(ValueError):
    """The supplied link could not be imported as a public job offer."""


class _OfferHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.visible_parts: list[str] = []
        self.json_ld: list[str] = []
        self._in_title = False
        self._skip_depth = 0
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value or "" for key, value in attrs}
        if tag == "meta":
            key = values.get("property") or values.get("name") or ""
            content = values.get("content", "").strip()
            if key and content:
                self.meta[key.casefold()] = content
        elif tag == "title":
            self._in_title = True
        elif tag == "script":
            self._in_json_ld = (
                values.get("type", "").casefold() == "application/ld+json"
            )
            self._json_ld_parts = []
            self._skip_depth += 1
        elif tag in _BLOCKED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            self.visible_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "script":
            if self._in_json_ld:
                self.json_ld.append("".join(self._json_ld_parts))
            self._in_json_ld = False
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCKED_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            self.visible_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_parts.append(data)
        elif self._in_title:
            self.title_parts.append(data)
        elif not self._skip_depth:
            self.visible_parts.append(data)


def validate_offer_url(value: str) -> str:
    url = value.strip()
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise JobImportError("The offer URL is invalid.") from exc
    hostname = (parsed.hostname or "").removeprefix("www.")
    valid_path = any(
        parsed.path.casefold().startswith(prefix)
        for prefix in _PORTAL_PATHS.get(hostname, ())
    )
    if (
        parsed.scheme != "https"
        or parsed.hostname not in _ALLOWED_HOSTS
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or not valid_path
    ):
        raise JobImportError(
            "Use a public HTTPS offer link from Pracuj.pl, OLX Praca, No Fluff Jobs, Just Join IT or RocketJobs."
        )
    return url


def _normalise_text(value: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def _html_to_text(value: str) -> str:
    parser = _OfferHTMLParser()
    parser.feed(value)
    return _normalise_text("\n".join(parser.visible_parts))


def _find_job_posting(value: object) -> dict[str, object] | None:
    if isinstance(value, list):
        for item in value:
            found = _find_job_posting(item)
            if found:
                return found
    elif isinstance(value, dict):
        types = value.get("@type", [])
        if isinstance(types, str):
            types = [types]
        if isinstance(types, list) and "JobPosting" in types:
            return value
        graph = value.get("@graph")
        if graph:
            return _find_job_posting(graph)
    return None


def _structured_job(parser: _OfferHTMLParser) -> dict[str, object]:
    for raw in parser.json_ld:
        try:
            posting = _find_job_posting(json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            continue
        if posting:
            return posting
    return {}


def _plain_value(value: object) -> str:
    if isinstance(value, str):
        return _html_to_text(value) if "<" in value else _normalise_text(value)
    if isinstance(value, list):
        return ", ".join(part for item in value if (part := _plain_value(item)))
    if isinstance(value, dict):
        for key in ("name", "value", "description", "text"):
            if key in value:
                return _plain_value(value[key])
    return ""


def _job_location(value: object) -> str:
    locations = value if isinstance(value, list) else [value]
    found: list[str] = []
    for location in locations:
        if not isinstance(location, dict):
            continue
        address = location.get("address", location)
        if not isinstance(address, dict):
            continue
        parts = [
            _plain_value(address.get(key))
            for key in ("addressLocality", "addressRegion", "addressCountry")
        ]
        joined = ", ".join(dict.fromkeys(part for part in parts if part))
        if joined and joined not in found:
            found.append(joined)
    return "; ".join(found)


def _job_req_id(url: str) -> str:
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    for key in ("offerid", "jobid", "jobreqid", "reqid", "id"):
        value = next(
            (items[0] for name, items in query.items() if name.casefold() == key), ""
        )
        if value:
            return value[:100]
    olx_id = re.search(r"-(ID[a-zA-Z0-9]+)(?:\.html)?$", unquote(parsed.path))
    if olx_id:
        return olx_id.group(1)[:100]
    match = re.search(
        r"(?:,oferta,|/oferta/)([^/,?]+)", unquote(parsed.path), re.IGNORECASE
    )
    if match:
        return match.group(1)[:100]
    path_parts = [part for part in unquote(parsed.path).split("/") if part]
    if path_parts and path_parts[-1].casefold() not in {
        "job",
        "job-offer",
        "job-offers",
    }:
        return path_parts[-1][:100]
    return ""


def _format_offer(
    parser: _OfferHTMLParser, posting: dict[str, object], url: str
) -> tuple[str, str, str]:
    role = _plain_value(posting.get("title")) or parser.meta.get("og:title", "")
    role = role or _normalise_text("".join(parser.title_parts))
    role = re.sub(
        r"\s*[|–-]\s*(?:Pracuj\.pl|OLX(?:\.pl)?|No Fluff Jobs|Just Join IT|RocketJobs(?:\.pl)?).*$",
        "",
        role,
        flags=re.I,
    )
    company = _plain_value(posting.get("hiringOrganization"))
    description = _plain_value(posting.get("description"))
    metadata_description = parser.meta.get("og:description", "") or parser.meta.get(
        "description", ""
    )

    details: list[tuple[str, str]] = [
        ("Lokalizacja", _job_location(posting.get("jobLocation"))),
        ("Rodzaj umowy", _plain_value(posting.get("employmentType"))),
        ("Zakres obowiązków", _plain_value(posting.get("responsibilities"))),
        ("Wymagania", _plain_value(posting.get("qualifications"))),
        ("Umiejętności", _plain_value(posting.get("skills"))),
        ("Wykształcenie", _plain_value(posting.get("educationRequirements"))),
        ("Doświadczenie", _plain_value(posting.get("experienceRequirements"))),
        ("Benefity", _plain_value(posting.get("jobBenefits"))),
    ]
    sections = [
        f"Stanowisko: {role}" if role else "",
        f"Firma: {company}" if company else "",
    ]
    sections.extend(f"{label}: {value}" for label, value in details if value)
    if description:
        sections.append(description)
    else:
        if metadata_description:
            sections.append(metadata_description)
        visible_text = _normalise_text("\n".join(parser.visible_parts))
        if len(visible_text) > 300:
            sections.append(visible_text)
    content = "\n\n".join(section for section in sections if section)
    if len(content) < 50:
        raise JobImportError(
            "The offer page did not expose enough job-description text."
        )
    if len(content) > MAX_JOB_CHARACTERS:
        raise JobImportError(
            "The extracted job description is too long to add to the queue."
        )
    return role[:300], company[:300], content


async def _import_with_reader(url: str) -> dict[str, str]:
    """Retry a portal-blocked public offer through Jina Reader.

    Only the canonical public offer path is sent to the reader; tracking query
    parameters are deliberately omitted. The reader is a fallback for portal
    anti-bot responses, not the primary fetch path.
    """
    parsed = urlsplit(url)
    clean_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    reader_url = f"https://r.jina.ai/{clean_url}"
    timeout = httpx.Timeout(45.0, connect=8.0)
    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        headers={"Accept": "application/json"},
    ) as client:
        response = await client.get(reader_url)
        if response.status_code != 200:
            raise JobImportError(
                "The portal blocked direct access and the fallback reader could not retrieve the offer."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise JobImportError(
                "The fallback reader returned an invalid response."
            ) from exc

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise JobImportError("The fallback reader could not read this offer.")

    final_url = data.get("finalUrl") or data.get("url")
    if isinstance(final_url, str) and final_url:
        validate_offer_url(final_url)

    content = data.get("content")
    if not isinstance(content, str):
        raise JobImportError("The fallback reader found no job-description text.")
    content = content.strip()
    if len(content) < 50:
        raise JobImportError(
            "The offer page did not expose enough job-description text."
        )
    if len(content) > MAX_JOB_CHARACTERS:
        raise JobImportError("The extracted job description is too long to import.")

    title = str(data.get("title") or "").strip()
    title = re.sub(r"^Oferta pracy\s+", "", title, flags=re.I)
    company_match = re.search(
        r"##\s*Siedziba firmy\s*.*?!\[[^\]]*?:\s*([^\]]+)\]",
        content,
        flags=re.I | re.S,
    )
    company = company_match.group(1).strip() if company_match else ""
    role = title.split(", ", 1)[0].strip()
    if company and title.startswith(role):
        role = re.sub(rf"\s*,?\s*{re.escape(company)}(?:,.*)?$", "", title).strip(", ")
    description = "\n\n".join(
        part
        for part in (
            f"Stanowisko: {role}" if role else "",
            f"Firma: {company}" if company else "",
            content,
        )
        if part
    )
    return {
        "source_url": url,
        "job_description": description,
        "role": role[:300],
        "company": company[:300],
        "job_req_id": _job_req_id(url),
    }


async def import_job_offer(url: str) -> dict[str, str]:
    """Fetch a supported public job offer without following foreign redirects."""
    current_url = validate_offer_url(url)
    timeout = httpx.Timeout(12.0, connect=5.0)
    headers = {
        "User-Agent": "CVKA job-offer importer/1.0",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
    }
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, headers=headers
    ) as client:
        for redirect_count in range(_MAX_REDIRECTS + 1):
            async with client.stream("GET", current_url) as response:
                if response.is_redirect:
                    if redirect_count == _MAX_REDIRECTS:
                        raise JobImportError(
                            "The offer page redirected too many times."
                        )
                    location = response.headers.get("location")
                    if not location:
                        raise JobImportError("The offer link could not be opened.")
                    current_url = validate_offer_url(urljoin(current_url, location))
                    continue
                if response.status_code != 200:
                    if response.status_code in {403, 429, 503}:
                        logger.info(
                            "Portal returned %s; retrying offer import through the fallback reader",
                            response.status_code,
                        )
                        return await _import_with_reader(url)
                    raise JobImportError("The offer is unavailable or has expired.")
                if "html" not in response.headers.get("content-type", "").casefold():
                    raise JobImportError(
                        "The link does not point to an HTML job offer."
                    )
                length = response.headers.get("content-length")
                if length and length.isdigit() and int(length) > _MAX_PAGE_BYTES:
                    raise JobImportError("The offer page is too large to import.")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > _MAX_PAGE_BYTES:
                        raise JobImportError("The offer page is too large to import.")
                encoding = response.encoding or "utf-8"
                html = bytes(body).decode(encoding, errors="replace")
                parser = _OfferHTMLParser()
                parser.feed(html)
                posting = _structured_job(parser)
                if not posting:
                    # Some portals expose the posting in generic JSON-LD only under
                    # a graph; this fallback keeps metadata useful when they do not.
                    posting = {}
                role, company, content = _format_offer(parser, posting, current_url)
                return {
                    "source_url": current_url,
                    "job_description": content,
                    "role": role,
                    "company": company,
                    "job_req_id": _job_req_id(current_url),
                }
    raise JobImportError("The offer link could not be opened.")


async def import_pracuj_offer(url: str) -> dict[str, str]:
    """Backward-compatible name for existing integrations."""
    return await import_job_offer(url)
