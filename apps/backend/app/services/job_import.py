"""Import public job offers from supported Polish job portals."""

import json
import logging
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import (
    parse_qs,
    parse_qsl,
    unquote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

import httpx

from app.ai_limits import MAX_JOB_CHARACTERS

logger = logging.getLogger(__name__)

_PORTAL_PATHS = {
    "pracuj.pl": ("/praca/",),
    "olx.pl": ("/oferta/praca/", "/d/oferta/"),
    "nofluffjobs.com": ("/pl/job/", "/job/"),
    "justjoin.it": ("/job-offer/", "/job-offers/"),
    "rocketjobs.pl": ("/oferta-pracy/",),
}
_ALLOWED_HOSTS = {
    host for domain in _PORTAL_PATHS for host in (domain, f"www.{domain}")
} | {"it.pracuj.pl"}
_MAX_PAGE_BYTES = 3_000_000
_MAX_REDIRECTS = 4
_MAX_SEARCH_PAGE_BYTES = 8_000_000
_BLOCKED_TAGS = {"script", "style", "noscript", "svg", "iframe"}
_BLOCK_TAGS = {"br", "div", "p", "li", "section", "article", "h1", "h2", "h3"}


class JobImportError(ValueError):
    """The supplied link could not be imported as a public job offer."""


def _is_pracuj_host(host: str | None) -> bool:
    """Match the Pracuj apex or a one-level official category subdomain."""
    return bool(host and re.fullmatch(r"(?:[a-z0-9-]+\.)?pracuj\.pl", host))


def _validate_search_url(value: str) -> str:
    """Accept only public filtered search pages from the two supported portals."""
    url = value.strip()
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise JobImportError("The search URL is invalid.") from exc
    host = parsed.hostname or ""
    pracuj_path = unquote(parsed.path).rstrip("/")
    is_pracuj_host = _is_pracuj_host(host)
    has_pracuj_path_filter = bool(
        re.search(r";(?:cc|ct|kw|wp|p)(?:[,=]|$)", pracuj_path, re.IGNORECASE)
    )
    query_keys = {
        key.casefold() for key, _ in parse_qsl(parsed.query, keep_blank_values=True)
    }
    has_pracuj_query_filter = bool(
        query_keys
        & {
            "cc",
            "et",
            "wm",
            "wp",
            "kw",
            "rd",
            "sc",
            "latitude",
            "longitude",
            "pn",
        }
    )
    is_pracuj_route = pracuj_path == "/praca" or pracuj_path.startswith(
        ("/praca/", "/praca;")
    )
    is_pracuj_search_path = (
        is_pracuj_host
        and is_pracuj_route
        and ",oferta," not in pracuj_path.casefold()
        and "/oferta/" not in pracuj_path.casefold()
        and (
            pracuj_path == "/praca" or has_pracuj_path_filter or has_pracuj_query_filter
        )
    )
    valid_path = (is_pracuj_search_path) or (
        host in {"olx.pl", "www.olx.pl"} and parsed.path.startswith("/praca/")
    )
    if (
        parsed.scheme != "https"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or not valid_path
    ):
        raise JobImportError("Use a public Pracuj.pl or OLX Praca search link.")
    return url


def _set_query_parameter(
    query: list[tuple[str, str]], key: str, value: str
) -> list[tuple[str, str]]:
    """Replace one pagination parameter without dropping repeated filters."""
    return [(name, item) for name, item in query if name != key] + [(key, value)]


def _olx_pagination_query(
    api_query: list[tuple[str, str]],
    search_query: list[tuple[str, str]],
    offset: int,
) -> list[tuple[str, str]]:
    """Keep source search filters when OLX's API pagination link omits them."""
    source_filters = [
        (key, value) for key, value in search_query if key.startswith("search[")
    ]
    query = [(key, value) for key, value in api_query if key != "offset"]
    api_counts = Counter(query)
    source_counts: Counter[tuple[str, str]] = Counter()
    for pair in source_filters:
        source_counts[pair] += 1
        if source_counts[pair] > api_counts[pair]:
            query.append(pair)
    return [*query, ("offset", str(offset))]


def _summary_sentence(value: str) -> str:
    """Return the first concise sentence found in a listing description."""
    text = _normalise_text(value)
    if not text:
        return ""
    text = (
        re.split(r"\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9])", text, maxsplit=1)[0]
        if "\n" in text
        else text
    )
    text = re.sub(
        r"^(?:your responsibilities|responsibilities|twój zakres obowiązków|"
        r"zakres obowiązków|obowiązki)\s*[,;:—-]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    text = text.strip(" \t\r\n.,;:-")
    if text:
        text = text[0].upper() + text[1:]
    if len(text) > 240:
        text = text[:237].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    if text and text[-1] not in ".!?…":
        text += "."
    return text


def _search_offer(
    source_url: str,
    role: object,
    company: object,
    location: object,
    description: object,
) -> dict[str, str] | None:
    if not isinstance(source_url, str) or not source_url.startswith("https://"):
        return None
    parsed = urlsplit(source_url)
    if not (
        _is_pracuj_host(parsed.hostname) or parsed.hostname in {"www.olx.pl", "olx.pl"}
    ):
        return None
    if not any(
        parsed.path.startswith(prefix)
        for prefix in ("/praca/", "/oferta/praca/", "/d/oferta/")
    ):
        return None
    role_text = _plain_value(role)[:300]
    description_text = _plain_value(description)
    return {
        "source_url": source_url,
        "role": role_text or "Oferta pracy",
        "company": _plain_value(company)[:300],
        "location": _plain_value(location)[:300],
        "summary": _summary_sentence(description_text),
    }


def _pracuj_page(html: str) -> tuple[list[dict[str, str]], int, int]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not match:
        raise JobImportError("Pracuj.pl search results could not be read.")
    try:
        page_props = json.loads(match.group(1))["props"]["pageProps"]
        criteria = page_props.get("searchCriteria", {})
        query = next(
            item
            for item in page_props["dehydratedState"]["queries"]
            if item.get("queryKey", [None])[0] == "jobOffers"
        )
        data = query["state"]["data"]
        grouped_offers = data.get("groupedOffers", [])
        total_groups = int(data.get("groupedOffersTotalCount", len(grouped_offers)))
        page_size = int(criteria.get("rop", 50))
    except (
        KeyError,
        TypeError,
        ValueError,
        StopIteration,
        json.JSONDecodeError,
    ) as exc:
        raise JobImportError("Pracuj.pl search results could not be read.") from exc

    offers: list[dict[str, str]] = []
    for group in grouped_offers:
        if not isinstance(group, dict):
            continue
        locations = group.get("offers", [])
        if not isinstance(locations, list):
            continue
        for item in locations:
            if not isinstance(item, dict):
                continue
            offer = _search_offer(
                item.get("offerAbsoluteUri", ""),
                group.get("jobTitle", ""),
                group.get("companyName", ""),
                item.get("displayWorkplace", ""),
                group.get("jobDescription", ""),
            )
            if offer:
                offers.append(offer)
    return offers, total_groups, max(1, page_size)


def _olx_page(html: str) -> tuple[dict[str, object], str]:
    match = re.search(r"__PRERENDERED_STATE__\s*=\s*(\"(?:\\.|[^\"\\])*\")", html)
    if not match:
        raise JobImportError("OLX search results could not be read.")
    try:
        raw_state = json.loads(match.group(1))
        state = json.loads(raw_state) if isinstance(raw_state, str) else raw_state
        listing = state["listing"]["listing"]
        api_url = listing["links"].get("first") or listing["links"]["self"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise JobImportError("OLX search results could not be read.") from exc
    api = urlsplit(api_url)
    if (
        api.scheme != "https"
        or api.hostname not in {"www.olx.pl", "olx.pl"}
        or api.path != "/api/v1/offers"
    ):
        raise JobImportError("OLX search results could not be read.")
    return listing, api_url


def _olx_listing_offers(listing: dict[str, object]) -> list[dict[str, str]]:
    """Convert one rendered OLX search page into queue-ready offer summaries."""
    offers: list[dict[str, str]] = []
    ads = listing.get("ads", [])
    if not isinstance(ads, list):
        return offers
    for item in ads:
        if not isinstance(item, dict):
            continue
        location = item.get("location", {})
        place = location.get("pathName", "") if isinstance(location, dict) else ""
        user = item.get("user", {})
        offer = _search_offer(
            item.get("url", ""),
            item.get("title", ""),
            user.get("name", "") if isinstance(user, dict) else "",
            place,
            item.get("description", ""),
        )
        if offer:
            offers.append(offer)
    return offers


def _olx_search_page_url(search_url: str, page_number: int) -> str:
    """Set OLX's HTML search-page parameter while preserving every filter."""
    parsed = urlsplit(search_url)
    query = _set_query_parameter(
        parse_qsl(parsed.query, keep_blank_values=True), "page", str(page_number)
    )
    return urlunsplit(parsed._replace(query=urlencode(query)))


def _is_cloudfront_block(response: httpx.Response) -> bool:
    """Recognize the OLX edge response that blocks its JSON pagination API."""
    edge = " ".join(
        (
            response.headers.get("server", ""),
            response.headers.get("via", ""),
            response.headers.get("x-cache", ""),
            response.text[:2000],
        )
    ).casefold()
    return response.status_code in {403, 429} and (
        "cloudfront" in edge or "request could not be satisfied" in edge
    )


async def _get_same_host(
    client: httpx.AsyncClient,
    url: str,
    allowed_hosts: set[str],
    path_prefix: str,
) -> httpx.Response:
    """Follow canonical redirects only when they stay on the expected portal path."""
    current_url = url
    for redirect_count in range(_MAX_REDIRECTS + 1):
        response = await client.get(current_url)
        if not response.is_redirect:
            return response
        if redirect_count == _MAX_REDIRECTS:
            raise JobImportError("The search page redirected too many times.")
        location = response.headers.get("location")
        if not location:
            raise JobImportError("The search page could not be opened.")
        redirected = urlsplit(urljoin(current_url, location))
        if (
            redirected.scheme != "https"
            or redirected.hostname not in allowed_hosts
            or redirected.port not in (None, 443)
            or not redirected.path.startswith(path_prefix)
        ):
            raise JobImportError(
                "The search page redirected outside the supported portal."
            )
        current_url = urlunsplit(redirected)
    raise JobImportError("The search page could not be opened.")


async def import_job_search(url: str) -> dict[str, object]:
    """Read every offer from a filtered Pracuj.pl or OLX Praca search."""
    search_url = _validate_search_url(url)
    parsed = urlsplit(search_url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
    }
    timeout = httpx.Timeout(30.0, connect=8.0)
    async with httpx.AsyncClient(
        timeout=timeout, headers=headers, follow_redirects=False
    ) as client:
        partial = False
        blocked_page: int | None = None
        http_status: int | None = None
        try:
            is_pracuj = _is_pracuj_host(parsed.hostname)
            request_url = search_url
            search_query = parse_qsl(parsed.query, keep_blank_values=True)
            if is_pracuj and any(key == "pn" for key, _ in search_query):
                request_url = urlunsplit(
                    parsed._replace(
                        query=urlencode(_set_query_parameter(search_query, "pn", "1"))
                    )
                )
            elif not is_pracuj and any(key == "page" for key, _ in search_query):
                request_url = _olx_search_page_url(search_url, 1)
                search_query = parse_qsl(
                    urlsplit(request_url).query, keep_blank_values=True
                )
            portal_hosts = (
                {"pracuj.pl", "www.pracuj.pl", parsed.hostname}
                if is_pracuj and parsed.hostname
                else {"olx.pl", "www.olx.pl"}
            )
            response = await _get_same_host(
                client,
                request_url,
                portal_hosts,
                "/praca" if is_pracuj else "/praca/",
            )
            response.raise_for_status()
            if len(response.content) > _MAX_SEARCH_PAGE_BYTES:
                raise JobImportError("The search results page is too large to read.")
            html = response.text

            if is_pracuj:
                first_page, total_groups, page_size = _pracuj_page(html)
                all_offers = list(first_page)
                page_count = (total_groups + page_size - 1) // page_size
                query = [
                    (key, value)
                    for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                    if key not in {"pn", "rop"}
                ]
                query.append(("rop", str(page_size)))
                for page_number in range(2, page_count + 1):
                    page_query = _set_query_parameter(query, "pn", str(page_number))
                    page_url = urlunsplit(parsed._replace(query=urlencode(page_query)))
                    page_response = await _get_same_host(
                        client, page_url, portal_hosts, "/praca"
                    )
                    page_response.raise_for_status()
                    if len(page_response.content) > _MAX_SEARCH_PAGE_BYTES:
                        raise JobImportError(
                            "A Pracuj.pl results page is too large to read."
                        )
                    page_offers, _, _ = _pracuj_page(page_response.text)
                    all_offers.extend(page_offers)
                total_count = len(all_offers)
            else:
                listing, api_url = _olx_page(html)
                api_query = parse_qsl(urlsplit(api_url).query, keep_blank_values=True)
                limit = max(
                    1,
                    int(
                        next(
                            (value for key, value in api_query if key == "limit"), "40"
                        )
                    ),
                )
                total_count = int(listing.get("totalElements", 0))
                first_page_ads = listing.get("ads", [])
                first_page_size = (
                    len(first_page_ads) if isinstance(first_page_ads, list) else 0
                )
                all_offers = _olx_listing_offers(listing)
                for offset in range(limit, total_count, limit):
                    paged_api_query = _olx_pagination_query(
                        api_query,
                        parse_qsl(parsed.query, keep_blank_values=True),
                        offset,
                    )
                    paged_api_url = urlunsplit(
                        urlsplit(api_url)._replace(query=urlencode(paged_api_query))
                    )
                    client.headers.update(
                        {
                            "Accept": "application/json",
                            "Referer": search_url,
                            "Origin": f"{parsed.scheme}://{parsed.netloc}",
                        }
                    )
                    api_response = await _get_same_host(
                        client, paged_api_url, portal_hosts, "/api/v1/offers"
                    )
                    try:
                        api_response.raise_for_status()
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code not in {403, 429}:
                            raise
                        if _is_cloudfront_block(api_response) and first_page_size:
                            # The rendered HTML includes promoted ads from earlier
                            # pages, so its visible row count is larger than the
                            # underlying pagination stride from OLX's API links.
                            page_count = (total_count + limit - 1) // limit
                            for page_number in range(2, page_count + 1):
                                page_url = _olx_search_page_url(search_url, page_number)
                                page_response = await _get_same_host(
                                    client, page_url, portal_hosts, "/praca/"
                                )
                                if page_response.is_error:
                                    partial = True
                                    blocked_page = page_number
                                    http_status = page_response.status_code
                                    break
                                page_listing, _ = _olx_page(page_response.text)
                                all_offers.extend(_olx_listing_offers(page_listing))
                        else:
                            partial = True
                            blocked_page = offset // limit + 1
                            http_status = exc.response.status_code
                        break
                    payload = api_response.json()
                    for item in payload.get("data", []):
                        if not isinstance(item, dict):
                            continue
                        location = item.get("location", {})
                        place = (
                            location.get("pathName", "")
                            if isinstance(location, dict)
                            else ""
                        )
                        offer = _search_offer(
                            item.get("url", ""),
                            item.get("title", ""),
                            (
                                item.get("user", {}).get("name", "")
                                if isinstance(item.get("user"), dict)
                                else ""
                            ),
                            place,
                            item.get("description", ""),
                        )
                        if offer:
                            all_offers.append(offer)
        except httpx.HTTPError as exc:
            logger.exception("Failed to read job search results")
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {
                403,
                429,
            }:
                raise JobImportError(
                    "The job portal refused the request "
                    f"(HTTP {exc.response.status_code}). Try again later."
                ) from exc
            raise JobImportError("The job search results could not be loaded.") from exc

    unique_offers: list[dict[str, str]] = []
    if partial:
        # A partial response represents the portal's available first-page slice;
        # retain every parsed row instead of silently shrinking that slice.
        unique_offers = all_offers
    else:
        seen_urls: set[str] = set()
        for offer in all_offers:
            if offer["source_url"] not in seen_urls:
                seen_urls.add(offer["source_url"])
                unique_offers.append(offer)
        if not is_pracuj and len(unique_offers) < total_count:
            partial = True
    response: dict[str, object] = {
        "offers": unique_offers,
        "total_count": total_count if partial else len(unique_offers),
        "partial": partial,
        "warning": None,
        "blocked_page": blocked_page,
        "http_status": http_status,
    }
    if partial:
        if blocked_page is not None and http_status is not None:
            response["warning"] = (
                f"Partial OLX import: {len(unique_offers)} of {total_count} offers loaded; "
                f"OLX blocked page {blocked_page} with HTTP {http_status}."
            )
        else:
            response["warning"] = (
                f"Partial OLX import: {len(unique_offers)} of {total_count} offers loaded; "
                "the search pages returned fewer unique offer links than OLX reported."
            )
    return response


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
    if hostname == "it.pracuj.pl":
        hostname = "pracuj.pl"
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


def _olx_description(value: object) -> str:
    """Repair line breaks introduced around inline formatting in OLX text."""
    if not isinstance(value, str):
        return _plain_value(value)
    text = _html_to_text(value) if "<" in value else _normalise_text(value)
    lines = text.splitlines()
    if not lines:
        return ""

    paragraphs: list[str] = []
    current = lines[0]
    for line in lines[1:]:
        normalized = line.strip()
        continuation = (
            normalized[:1].islower()
            or normalized.startswith(",")
            or bool(re.match(r"[-–—]\s+[a-ząćęłńóśźż]", normalized, re.I))
        )
        if current.endswith((".", "!", "?", ":")) or not continuation:
            paragraphs.append(current)
            current = normalized
        elif normalized.startswith(","):
            current = f"{current.rstrip()}{normalized}"
        else:
            current = f"{current.rstrip()} {normalized}"
    paragraphs.append(current)
    return "\n".join(paragraphs)


def _employment_type(value: object, description: str) -> str:
    """Prefer the contract type stated in the offer over portal enum values."""
    text = description.casefold()
    has_mandate = bool(re.search(r"umow[ęae]?\s+zlecen(?:ie|ia)|\buzl\b", text))
    has_employment = bool(re.search(r"umow[ęae]?\s+o\s+pracę|\buop\b", text))
    if has_mandate and has_employment:
        return "Umowa zlecenie lub umowa o pracę"
    if has_mandate:
        return "Umowa zlecenie"
    if has_employment:
        return "Umowa o pracę"

    normalized = _plain_value(value).strip()
    return {
        "FULL_TIME": "Pełny etat",
        "PART_TIME": "Niepełny etat",
        "CONTRACTOR": "Kontrakt",
        "TEMPORARY": "Praca tymczasowa",
        "INTERN": "Staż",
        "VOLUNTEER": "Wolontariat",
        "PER_DIEM": "Praca dorywcza",
    }.get(normalized.upper(), normalized)


def _experience_requirement(value: object) -> str:
    normalized = _plain_value(value).strip()
    if normalized.casefold() in {
        "no requirements",
        "no requirement",
        "no experience required",
        "not required",
    }:
        return "Brak wymagań"
    return normalized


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


def trim_pracuj_application_tail(content: str) -> str:
    """Remove Pracuj application widgets and the page footer from pasted text."""
    content = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", content)
    patterns = (
        r"^\s*(?:#{1,6}\s*)?(?:[-*]\s*)?\*{0,2}\s*(?:Aplikuj na ofertę|Aplikuj szybko|Apply quickly|Apply for (?:the )?(?:job|offer))\b",
        r"^\s*(?:#{1,6}\s*)?(?:Aplikuj na ofertę|Apply for (?:the )?offer)\s*$",
        r"^\s*(?:Klikając w przycisk [“\"']?Aplikuj|By clicking [“\"']?Apply)",
        r"^\s*(?:Zapisz Drukuj Udostępnij|Save Print Share)\s*$",
    )
    cut_points = [
        match.start()
        for pattern in patterns
        if (match := re.search(pattern, content, flags=re.I | re.M))
    ]
    if cut_points:
        content = content[: min(cut_points)]
    return re.sub(r"\n{3,}", "\n\n", content).rstrip()


def _trim_pracuj_reader_content(content: str) -> tuple[str, str]:
    """Keep the offer details from Jina's full-page Pracuj capture."""
    content = trim_pracuj_application_tail(content)
    company_match = re.search(
        r"^##\s+(.+?)\s*\[(?:O firmie|About the company)\]",
        content,
        flags=re.I | re.M,
    )
    company = company_match.group(1).strip() if company_match else ""

    details_match = re.search(
        r"^##\s+(?:Dodatkowe informacje|Additional information)\s*$",
        content,
        flags=re.I | re.M,
    )
    if not details_match:
        details_match = re.search(
            r"^##\s+(?:Twój zakres obowiązków|Your responsibilities)\s*$",
            content,
            flags=re.I | re.M,
        )
        if not details_match:
            return content, company

    summary_items: list[str] = []
    if company_match and company_match.start() < details_match.start():
        summary = content[company_match.end() : details_match.start()]
        for line in summary.splitlines():
            item = re.match(r"^\s*[*•-]\s+(.+?)\s*$", line)
            if not item:
                continue
            value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", item.group(1))
            if re.search(
                r"valid for|ważna jeszcze|ważne jeszcze|expires|do \d{1,2}\s+(?:sty|lut|mar|kwi|maj|cze|lip|sie|wrz|paź|lis|gru)",
                value,
                flags=re.I,
            ):
                continue
            summary_items.append(value.strip())

    content = content[details_match.start() :]
    if summary_items:
        summary_heading = (
            "## Informacje o ofercie"
            if "dodatkowe informacje" in details_match.group(0).casefold()
            else "## Offer details"
        )
        content = (
            summary_heading
            + "\n\n"
            + "\n".join(f"* {item}" for item in summary_items)
            + "\n\n"
            + content
        )
    # Reader output wraps navigation and apply controls in Markdown links.
    # Unwrap those before looking for section boundaries so the labels match.
    content = trim_pracuj_application_tail(content)
    end_positions: list[int] = []
    for pattern in (
        r"^##\s+(?:Sprawdź podobne oferty|Podobne oferty|Related offers|Similar offers)",
        r"^##\s+(?:Cenimy Twoją prywatność|We value your privacy)",
        r"^\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:Aplikuj szybko|Aplikuj na ofertę|Apply quickly|Apply for (?:the )?job)\b",
        r"^\s*(?:\*\s*)?(?:Klikając w przycisk [“\"']?Aplikuj|By clicking [“\"']?Apply)",
        r"^\s*(?:\*\s*)?(?:Zapisz Drukuj Udostępnij|Save Print Share)\s*$",
    ):
        match = re.search(pattern, content, flags=re.I | re.M)
        if match:
            end_positions.append(match.start())
    if company:
        company_heading = re.search(
            rf"^##\s+{re.escape(company)}\s*$",
            content,
            flags=re.I | re.M,
        )
        if company_heading:
            end_positions.append(company_heading.start())
    if end_positions:
        content = content[: min(end_positions)]

    content = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", content)
    content = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", content)
    content = re.sub(
        r"(?m)^(\s*(?:\*\s*)?[^:\n]+)\s*\n\s*:\s*\n\s*",
        r"\1: ",
        content,
    )

    cleaned_lines: list[str] = []
    in_company_location = False
    skip_map_details = False
    route_labels = {
        "samochód",
        "komunikacja",
        "rower",
        "pieszo",
        "car",
        "public transport",
        "bike",
        "bicycle",
        "on foot",
    }
    for line in content.splitlines():
        normalized = re.sub(r"\s+", " ", line).strip()
        folded = normalized.casefold()
        if normalized.startswith("##"):
            skip_map_details = False
            in_company_location = folded in {
                "## company location",
                "## siedziba firmy",
            }
        elif skip_map_details:
            continue
        elif in_company_location and (
            folded in route_labels
            or "zlokalizuj się lub podaj dokładny adres" in folded
            or "locate yourself or provide an exact address" in folded
            or "check travel time" in folded
            or re.fullmatch(r"\d+(?:[.,]\d+)?\s*(?:km|min|miles?)", folded)
        ):
            skip_map_details = True
            continue
        if normalized in {"-", "–", "—"}:
            continue
        if cleaned_lines and normalized == cleaned_lines[-1].strip():
            continue
        cleaned_lines.append(line.rstrip())

    nonempty_next_is_heading: list[str] = []
    for index, line in enumerate(cleaned_lines):
        if line.lstrip().startswith("#"):
            next_line = next(
                (
                    candidate.strip()
                    for candidate in cleaned_lines[index + 1 :]
                    if candidate.strip()
                ),
                "",
            )
            if next_line.startswith("#"):
                continue
        nonempty_next_is_heading.append(line)

    content = re.sub(r"\n{3,}", "\n\n", "\n".join(nonempty_next_is_heading))
    return content.strip(), company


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
    if company.casefold() in {"confidential", "confidential company"}:
        company = "Nieujawniona"
    description = (
        _olx_description(posting.get("description"))
        if (urlsplit(url).hostname or "").removeprefix("www.") == "olx.pl"
        else _plain_value(posting.get("description"))
    )
    metadata_description = parser.meta.get("og:description", "") or parser.meta.get(
        "description", ""
    )

    details: list[tuple[str, str]] = [
        ("Lokalizacja", _job_location(posting.get("jobLocation"))),
        (
            "Rodzaj umowy",
            _employment_type(posting.get("employmentType"), f"{role}\n{description}"),
        ),
        ("Zakres obowiązków", _plain_value(posting.get("responsibilities"))),
        ("Wymagania", _plain_value(posting.get("qualifications"))),
        ("Umiejętności", _plain_value(posting.get("skills"))),
        ("Wykształcenie", _plain_value(posting.get("educationRequirements"))),
        (
            "Doświadczenie",
            _experience_requirement(posting.get("experienceRequirements")),
        ),
        ("Benefity", _plain_value(posting.get("jobBenefits"))),
    ]
    has_structured_content = any(
        _plain_value(posting.get(key))
        for key in (
            "responsibilities",
            "qualifications",
            "skills",
            "educationRequirements",
            "experienceRequirements",
            "jobBenefits",
        )
    )
    sections = [
        f"Stanowisko: {role}" if role else "",
        f"Firma: {company}" if company else "",
    ]
    sections.extend(f"{label}: {value}" for label, value in details if value)
    if description:
        sections.append(description)
    elif not has_structured_content:
        # A portal may expose the offer's structured fields but omit the
        # combined description. In that case the fields above are the clean
        # source of truth; appending all visible page text duplicates them and
        # pulls in navigation, widgets, and the employer footer.
        if metadata_description:
            sections.append(metadata_description)
        visible_text = _normalise_text("\n".join(parser.visible_parts))
        if len(visible_text) > 300:
            sections.append(visible_text)
    content = "\n\n".join(section for section in sections if section)
    if (urlsplit(url).hostname or "").removeprefix("www.") == "pracuj.pl":
        content = trim_pracuj_application_tail(content)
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
    company = ""
    if (urlsplit(url).hostname or "").removeprefix("www.") == "pracuj.pl":
        content, company = _trim_pracuj_reader_content(content)
    if len(content) < 50:
        raise JobImportError(
            "The offer page did not expose enough job-description text."
        )
    if len(content) > MAX_JOB_CHARACTERS:
        raise JobImportError("The extracted job description is too long to import.")

    title = str(data.get("title") or "").strip()
    title = re.sub(r"^Oferta pracy\s+", "", title, flags=re.I)
    if not company:
        company_match = re.search(
            r"##\s*Siedziba firmy\s*.*?!\[[^\]]*?:\s*([^\]]+)\]",
            content,
            flags=re.I | re.S,
        )
        company = company_match.group(1).strip() if company_match else ""
    if company.casefold() in {"confidential", "confidential company"}:
        company = "Nieujawniona"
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
