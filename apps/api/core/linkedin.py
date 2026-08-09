"""Builds the LinkedIn search URLs that a user-mediated browser tab opens.

Noxus never signs in on the user's behalf. These helpers only translate
structured search input into the same public search URL a person would reach by
typing the query into LinkedIn themselves; the operator's own browser tab does
the navigating.
"""

import json
from urllib.parse import urlencode

from .models import BrowserCapture

# LinkedIn's own job-search facet codes, keyed by the plain wording Noxus shows.
DATE_POSTED = {
    "any": "",
    "past_24_hours": "r86400",
    "past_week": "r604800",
    "past_month": "r2592000",
}
EXPERIENCE_LEVEL = {
    "internship": "1",
    "entry_level": "2",
    "associate": "3",
    "mid_senior": "4",
    "director": "5",
    "executive": "6",
}
EMPLOYMENT_TYPE = {
    "full_time": "F",
    "part_time": "P",
    "contract": "C",
    "temporary": "T",
    "internship": "I",
    "volunteer": "V",
    "other": "O",
}
WORKPLACE_TYPE = {"on_site": "1", "remote": "2", "hybrid": "3"}
JOB_SORT = {"relevance": "R", "most_recent": "DD"}

CAPTURE_KIND_BY_SLUG = {
    "linkedin-profile-collector": BrowserCapture.Kind.PROFILE,
    "linkedin-jobs-search": BrowserCapture.Kind.JOBS,
    "linkedin-people-search": BrowserCapture.Kind.PEOPLE,
}
BROWSER_CAPTURE_SLUGS = frozenset(CAPTURE_KIND_BY_SLUG)


def compose_location(actor_input: dict) -> str:
    """Join the city/region and country the way LinkedIn's location box expects."""
    parts = [
        str(actor_input.get(field, "")).strip()
        for field in ("location", "city", "region", "country")
    ]
    seen: list[str] = []
    for part in parts:
        if part and part.lower() not in {item.lower() for item in seen}:
            seen.append(part)
    return ", ".join(seen)


def _selected(actor_input: dict, field: str, table: dict[str, str]) -> list[str]:
    """Map one or many plain-wording choices onto LinkedIn's facet codes."""
    raw = actor_input.get(field)
    values = raw if isinstance(raw, list) else [raw]
    codes = [table.get(str(value).strip().lower(), "") for value in values if value]
    return [code for code in codes if code]


def job_search_url(actor_input: dict) -> str:
    query: dict[str, str] = {"keywords": str(actor_input.get("keywords", "")).strip()}
    location = compose_location(actor_input)
    if location:
        query["location"] = location
    if actor_input.get("geo_id"):
        query["geoId"] = str(actor_input["geo_id"]).strip()
    date_code = DATE_POSTED.get(str(actor_input.get("date_posted", "any")).lower(), "")
    if date_code:
        query["f_TPR"] = date_code
    for field, table, parameter in (
        ("experience_levels", EXPERIENCE_LEVEL, "f_E"),
        ("employment_types", EMPLOYMENT_TYPE, "f_JT"),
        ("workplace_types", WORKPLACE_TYPE, "f_WT"),
    ):
        codes = _selected(actor_input, field, table)
        if codes:
            query[parameter] = ",".join(codes)
    if actor_input.get("easy_apply_only"):
        query["f_AL"] = "true"
    query["sortBy"] = JOB_SORT.get(
        str(actor_input.get("sort_by", "relevance")).lower(), "R"
    )
    return "https://www.linkedin.com/jobs/search/?" + urlencode(query)


def people_search_url(actor_input: dict) -> str:
    """Compose the people query from role, skills, company, and location."""
    terms = [str(actor_input.get("keywords", "")).strip()]
    for field in ("skills", "current_company"):
        value = actor_input.get(field)
        if isinstance(value, list):
            terms.extend(str(item).strip() for item in value if str(item).strip())
        elif value:
            terms.append(str(value).strip())
    location = compose_location(actor_input)
    if location:
        terms.append(location)
    query = {
        "keywords": " ".join(term for term in terms if term),
        "origin": "GLOBAL_SEARCH_HEADER",
    }
    if actor_input.get("network_depth"):
        depths = actor_input["network_depth"]
        codes = [
            str(code).upper()
            for code in (depths if isinstance(depths, list) else [depths])
            if str(code).upper() in {"F", "S", "O"}
        ]
        if codes:
            query["network"] = json.dumps(codes, separators=(",", ":"))
    return "https://www.linkedin.com/search/results/people/?" + urlencode(query)


def target_url_for(slug: str, actor_input: dict) -> str:
    """The single page the operator's browser tab is asked to open."""
    if slug == "linkedin-jobs-search":
        return job_search_url(actor_input)
    if slug == "linkedin-people-search":
        return people_search_url(actor_input)
    if slug == "linkedin-profile-collector":
        return actor_input["urls"][0]
    raise ValueError(f"{slug} does not support user-mediated browser capture.")


def summarize(slug: str, actor_input: dict) -> str:
    """A short human description of what the browser tab is about to search."""
    if slug == "linkedin-profile-collector":
        return actor_input["urls"][0]
    keywords = str(actor_input.get("keywords", "")).strip()
    location = compose_location(actor_input)
    noun = "jobs" if slug == "linkedin-jobs-search" else "people"
    return f"{keywords or noun} in {location}" if location else keywords or noun
