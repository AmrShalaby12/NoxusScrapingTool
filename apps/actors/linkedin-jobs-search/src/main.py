import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from playwright.sync_api import sync_playwright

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


def codes(actor_input: dict, field: str, table: dict) -> str:
    raw = actor_input.get(field) or []
    values = raw if isinstance(raw, list) else [raw]
    selected = [table.get(str(value).strip().lower(), "") for value in values]
    return ",".join(code for code in selected if code)


def search_url(actor_input: dict) -> str:
    location = ", ".join(
        part
        for part in (
            str(actor_input.get("city", "")).strip(),
            str(actor_input.get("country", "")).strip(),
        )
        if part
    ) or str(actor_input.get("location", "")).strip()
    query = {"keywords": actor_input["keywords"]}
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
        value = codes(actor_input, field, table)
        if value:
            query[parameter] = value
    if actor_input.get("easy_apply_only"):
        query["f_AL"] = "true"
    query["sortBy"] = JOB_SORT.get(
        str(actor_input.get("sort_by", "relevance")).lower(), "R"
    )
    return "https://www.linkedin.com/jobs/search/?" + urlencode(query)


def restricted(page) -> bool:
    if any(
        item in page.url.lower()
        for item in ("/authwall", "/login", "/checkpoint", "/challenge")
    ):
        return True
    return (
        page.locator(
            'form[action*="login"]:visible, [data-test-id="authwall-form"]:visible, '
            '#captcha-internal:visible, iframe[src*="captcha"]:visible'
        ).count()
        > 0
    )


def has_session(context) -> bool:
    return any(
        cookie.get("name") == "li_at"
        for cookie in context.cookies("https://www.linkedin.com")
    )


def wait_for_login(page, context, destination: str, seconds: int) -> bool:
    page.goto(
        "https://www.linkedin.com/login?session_redirect="
        + quote(destination, safe=""),
        wait_until="commit",
        timeout=30_000,
    )
    page.bring_to_front()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if has_session(context):
            page.goto(destination, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(1_000)
            return not restricted(page)
        time.sleep(1)
    return False


def load_more(page, limit: int) -> None:
    """Scroll the visible result list until enough cards render or it stops growing."""
    previous = 0
    for _ in range(12):
        count = page.locator('[data-job-id], .job-card-container').count()
        if count >= limit or count == previous:
            break
        previous = count
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(900)


def extract_jobs(page, requested_url: str, limit: int) -> list[dict]:
    load_more(page, limit)
    return page.evaluate(
        """({ requestedUrl, limit }) => {
          const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
          const text = (node, selector) => clean(node.querySelector(selector)?.innerText);
          const cards = [...document.querySelectorAll('[data-job-id], .job-card-container, .jobs-search-results__list-item')];
          const seen = new Set();
          return cards.map((card) => {
            const link = card.querySelector('a[href*="/jobs/view"], a[href*="/jobs/collections"]');
            const url = (link?.href || '').split('?')[0];
            if (!url || seen.has(url)) return null;
            seen.add(url);
            const lines = clean(card.innerText).split('\\n').map(clean).filter(Boolean);
            const metadata = clean(card.querySelector('.job-card-container__metadata-wrapper, [class*="metadata"]')?.innerText);
            return {
              source_url: requestedUrl,
              collection_status: 'collected_visible_content',
              job_id: card.getAttribute('data-job-id') || '',
              job_url: url,
              title: text(card, '.job-card-list__title, .job-card-container__link, strong') || lines[0] || '',
              company: text(card, '.job-card-container__primary-description, [class*="subtitle"]') || lines[1] || '',
              location: text(card, '.job-card-container__metadata-item, [class*="caption"]') || lines[2] || '',
              posted: metadata,
              easy_apply: /easy apply/i.test(card.innerText),
              promoted: /promoted/i.test(card.innerText),
              visible_text: clean(card.innerText),
              captured_at: new Date().toISOString(),
            };
          }).filter(Boolean).slice(0, limit);
        }""",
        {"requestedUrl": requested_url, "limit": limit},
    )


def main() -> int:
    actor_input = json.loads(os.environ.get("ACTOR_INPUT", "{}"))
    output = Path(os.environ["DATASET_PATH"])
    output.parent.mkdir(parents=True, exist_ok=True)
    url = search_url(actor_input)
    profile_dir = Path(
        os.environ.get("ACTOR_BROWSER_PROFILE_DIR", "/tmp/noxus-linkedin-profile")
    )
    wait_seconds = int(actor_input.get("login_wait_seconds", 300))
    with output.open("w", encoding="utf-8") as stream, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(profile_dir),
            headless=False,
            viewport={"width": 1440, "height": 960},
            locale="en-US",
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            if restricted(page) and not wait_for_login(
                page, context, url, wait_seconds
            ):
                stream.write(
                    json.dumps(
                        {
                            "source_url": url,
                            "collection_status": "access_limited",
                            "reason": "manual_signin_not_completed_or_access_restricted",
                        }
                    )
                    + "\n"
                )
                return 0
            if restricted(page):
                stream.write(
                    json.dumps(
                        {
                            "source_url": url,
                            "collection_status": "access_limited",
                            "reason": "linkedin_access_restricted",
                        }
                    )
                    + "\n"
                )
                return 0
            for record in extract_jobs(page, url, int(actor_input.get("limit", 25))):
                stream.write(json.dumps(record) + "\n")
        finally:
            context.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
