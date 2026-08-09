import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlparse

from playwright.sync_api import sync_playwright


def validate_profile_url(raw_url: str) -> None:
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in {"linkedin.com", "www.linkedin.com"}:
        raise ValueError(
            "Only explicit https://www.linkedin.com/in/... profile URLs are allowed"
        )
    if not parsed.path.rstrip("/").startswith("/in/"):
        raise ValueError("Only LinkedIn member profile URLs under /in/ are supported")


def is_restricted(page) -> bool:
    restricted_paths = ("/authwall", "/login", "/checkpoint", "/challenge")
    if any(path in page.url.lower() for path in restricted_paths):
        return True
    return (
        page.locator(
            'form[action*="login"]:visible, [data-test-id="authwall-form"]:visible, '
            '#captcha-internal:visible, iframe[src*="captcha"]:visible'
        ).count()
        > 0
    )


def session_present(context) -> bool:
    return any(
        cookie.get("name") == "li_at"
        for cookie in context.cookies("https://www.linkedin.com")
    )


def wait_for_manual_login(
    page, context, destination_url: str, wait_seconds: int
) -> bool:
    page.goto(
        "https://www.linkedin.com/login?session_redirect="
        + quote(destination_url, safe=""),
        wait_until="commit",
        timeout=30_000,
    )
    page.bring_to_front()
    print(
        json.dumps(
            {
                "level": "info",
                "message": "LinkedIn sign-in is required. Complete it in the visible browser window.",
            }
        ),
        flush=True,
    )
    deadline = time.monotonic() + wait_seconds
    opened_destination = False
    while time.monotonic() < deadline:
        if page.is_closed():
            return False
        if session_present(context) and not opened_destination:
            page.goto(destination_url, wait_until="domcontentloaded", timeout=30_000)
            opened_destination = True
        if (
            opened_destination
            and not is_restricted(page)
            and page.locator("main h1, main h2").count() > 0
        ):
            return True
        time.sleep(1)
    return False


def visible_profile(page, url: str) -> dict:
    page.wait_for_timeout(750)
    return page.evaluate(
        """(requestedUrl) => {
          const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
          const main = document.querySelector('main') || document.body;
          const section = (names) => [...main.querySelectorAll('section')].find((node) => {
            const heading = clean(node.querySelector('h1,h2,h3')?.innerText).toLowerCase();
            return names.some((name) => heading === name || heading.includes(name));
          });
          const items = (node) => node ? [...node.querySelectorAll('li')]
            .map((item) => clean(item.innerText)).filter(Boolean).slice(0, 100) : [];
          const first = (selector) => clean(main.querySelector(selector)?.innerText);
          return {
            source_url: requestedUrl,
            final_url: location.href,
            collection_status: 'collected_visible_content',
            full_name: first('h1'),
            headline: first('.text-body-medium, [data-view-name*="profile-top-card"] h2'),
            location: first('.text-body-small.inline, [data-view-name*="profile-top-card"] .text-body-small'),
            about: clean(section(['about', 'summary'])?.innerText),
            experience: items(section(['experience'])),
            education: items(section(['education'])),
            skills: items(section(['skills'])),
            captured_at: new Date().toISOString(),
          };
        }""",
        url,
    )


def access_limited(url: str, reason: str) -> dict:
    return {"source_url": url, "collection_status": "access_limited", "reason": reason}


def main() -> int:
    actor_input = json.loads(os.environ.get("ACTOR_INPUT", "{}"))
    interactive = os.environ.get("ACTOR_INTERACTIVE_LOGIN", "false").lower() == "true"
    profile_dir = Path(
        os.environ.get("ACTOR_BROWSER_PROFILE_DIR", "/tmp/noxus-linkedin-profile")
    )
    output = Path(os.environ["DATASET_PATH"])
    output.parent.mkdir(parents=True, exist_ok=True)
    wait_seconds = int(actor_input.get("login_wait_seconds", 300))

    with output.open("w", encoding="utf-8") as stream, sync_playwright() as playwright:
        if not interactive:
            for url in actor_input.get("urls", []):
                stream.write(
                    json.dumps(access_limited(url, "interactive_local_signin_required"))
                    + "\n"
                )
            print(
                json.dumps(
                    {
                        "level": "warning",
                        "message": "Interactive LinkedIn sign-in is only available in local development mode.",
                    }
                ),
                flush=True,
            )
            return 0

        profile_dir.mkdir(parents=True, exist_ok=True)
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1440, "height": 960},
            locale="en-US",
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            for url in actor_input.get("urls", []):
                try:
                    validate_profile_url(url)
                    page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    if is_restricted(page) and not wait_for_manual_login(
                        page, context, url, wait_seconds
                    ):
                        record = access_limited(
                            url, "manual_signin_not_completed_or_access_restricted"
                        )
                    elif is_restricted(page):
                        record = access_limited(url, "linkedin_access_restricted")
                    else:
                        record = visible_profile(page, url)
                    stream.write(json.dumps(record) + "\n")
                    print(
                        json.dumps(
                            {
                                "level": "info",
                                "message": "LinkedIn profile handling completed",
                                "url": url,
                                "status": record["collection_status"],
                            }
                        ),
                        flush=True,
                    )
                except Exception as exc:
                    stream.write(
                        json.dumps(access_limited(url, f"error: {str(exc)[:300]}"))
                        + "\n"
                    )
                    print(
                        json.dumps(
                            {
                                "level": "warning",
                                "message": "LinkedIn profile was not collected",
                                "url": url,
                                "error": str(exc)[:300],
                            }
                        ),
                        flush=True,
                    )
        finally:
            context.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
