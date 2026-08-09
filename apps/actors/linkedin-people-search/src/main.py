import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from playwright.sync_api import sync_playwright


def search_url(actor_input: dict) -> str:
    terms = [str(actor_input.get("keywords", "")).strip()]
    skills = actor_input.get("skills") or []
    terms.extend(
        str(item).strip()
        for item in (skills if isinstance(skills, list) else [skills])
        if str(item).strip()
    )
    if actor_input.get("current_company"):
        terms.append(str(actor_input["current_company"]).strip())
    location = ", ".join(
        part
        for part in (
            str(actor_input.get("city", "")).strip(),
            str(actor_input.get("country", "")).strip(),
        )
        if part
    ) or str(actor_input.get("location", "")).strip()
    if location:
        terms.append(location)
    query = {
        "keywords": " ".join(term for term in terms if term),
        "origin": "GLOBAL_SEARCH_HEADER",
    }
    depths = actor_input.get("network_depth") or []
    codes = [
        str(code).upper()
        for code in (depths if isinstance(depths, list) else [depths])
        if str(code).upper() in {"F", "S", "O"}
    ]
    if codes:
        query["network"] = json.dumps(codes, separators=(",", ":"))
    return "https://www.linkedin.com/search/results/people/?" + urlencode(query)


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
    previous = 0
    for _ in range(12):
        count = page.locator('main li a[href*="/in/"]').count()
        if count >= limit or count == previous:
            break
        previous = count
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(900)


def extract_people(page, requested_url: str, limit: int) -> list[dict]:
    load_more(page, limit)
    return page.evaluate(
        """({ requestedUrl, limit }) => {
          const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
          const cards = [...document.querySelectorAll('main li, main [data-view-name*="search-entity-result"]')];
          const seen = new Set();
          return cards.map((card) => {
            const link = card.querySelector('a[href*="/in/"]');
            const url = (link?.href || '').split('?')[0];
            if (!url || seen.has(url)) return null;
            seen.add(url);
            const lines = clean(card.innerText).split('\\n').map(clean).filter(Boolean);
            const name = clean(card.querySelector('span[aria-hidden="true"]')?.innerText) || lines[0] || '';
            const degreeMatch = card.innerText.match(/\\b(1st|2nd|3rd\\+?)\\b/);
            return {
              source_url: requestedUrl,
              collection_status: 'collected_visible_content',
              profile_url: url,
              full_name: name,
              headline: lines.find((line) => line !== name && !/^(1st|2nd|3rd)/.test(line)) || '',
              location: lines[lines.length - 1] || '',
              connection_degree: degreeMatch ? degreeMatch[1] : '',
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
            for record in extract_people(page, url, int(actor_input.get("limit", 25))):
                stream.write(json.dumps(record) + "\n")
        finally:
            context.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
