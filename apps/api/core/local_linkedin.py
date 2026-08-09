"""Local, user-signed-in LinkedIn profile collection for the refresh queue.

This intentionally uses one visible, persistent Chromium profile on the
operator's own machine. Credentials and cookie values remain inside Chromium;
the API only receives profile fields that are visible to that signed-in session.
It never attempts to solve challenges or continue through an access wall.
"""

import re
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

from django.conf import settings


class LocalLinkedInError(RuntimeError):
    """A local browser session could not collect the requested profile."""


class LocalBrowserBusy(LocalLinkedInError):
    """The one safe local browser profile is already in use."""


_BROWSER_LOCK = threading.Lock()


PROFILE_SCRIPT = r"""
() => {
  const clean = (value) => (value || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  const main = document.querySelector("main") || document.body;
  const visible = (node) => {
    if (!node || node.closest("[aria-hidden='true']")) return false;
    const style = getComputedStyle(node);
    return style.display !== "none" && style.visibility !== "hidden" && style.opacity !== "0";
  };
  const firstText = (selectors, root = main) => {
    for (const selector of selectors) {
      for (const node of root.querySelectorAll(selector)) {
        const text = visible(node) ? clean(node.innerText || node.textContent) : "";
        if (text) return text;
      }
    }
    return "";
  };
  const sections = [...main.querySelectorAll("section")];
  const section = (names) => sections.find((node) => {
    const heading = clean(node.querySelector("h1,h2,h3")?.innerText).toLowerCase();
    return names.some((name) => heading === name || heading.includes(name));
  });
  const items = (node) => {
    if (!node) return [];
    let entries = [...node.querySelectorAll("li.pvs-list__paged-list-item, li.artdeco-list__item")];
    if (!entries.length) entries = [...node.querySelectorAll("li")];
    const seen = new Set();
    return entries.map((entry) => clean(entry.innerText)).filter((entry) => {
      if (!entry || seen.has(entry)) return false;
      seen.add(entry);
      return true;
    }).slice(0, 100);
  };
  const bodyText = (document.body?.innerText || "").slice(0, 5000);
  const limited = /\/authwall|\/login|\/checkpoint|\/challenge/i.test(location.href)
    || Boolean(document.querySelector('form[action*="login"], [data-test-id="authwall-form"], #captcha-internal, iframe[src*="captcha"]'))
    || /sign in|join linkedin|security verification|تسجيل الدخول|انضم إلى linkedin/i.test(bodyText);
  return {
    limited,
    full_name: firstText(["[data-view-name*='profile-top-card'] h1", ".pv-text-details__left-panel h1", "h1"]),
    headline: firstText(["[data-view-name*='profile-top-card'] .text-body-medium", ".pv-text-details__left-panel .text-body-medium", ".text-body-medium"]),
    location: firstText(["[data-view-name*='profile-top-card'] .text-body-small", ".pv-text-details__left-panel .text-body-small", ".text-body-small"]),
    about: clean(section(["about", "summary", "حول", "نبذة"])?.innerText),
    experience: items(section(["experience", "الخبرة", "الخبرات"])),
    education: items(section(["education", "التعليم"])),
    skills: items(section(["skills", "المهارات"])),
  };
}
"""


DETAIL_ITEMS_SCRIPT = r"""
() => {
  const clean = (value) => (value || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  const main = document.querySelector("main") || document.body;
  let entries = [...main.querySelectorAll("li.pvs-list__paged-list-item, li.artdeco-list__item")];
  if (!entries.length) entries = [...main.querySelectorAll("li")];
  const seen = new Set();
  return entries.map((entry) => clean(entry.innerText)).filter((entry) => {
    if (!entry || seen.has(entry)) return false;
    seen.add(entry);
    return true;
  }).slice(0, 200);
}
"""


class LocalLinkedInCollector:
    """Collect only visible profile data using a persistent local browser."""

    def __init__(self) -> None:
        self.profile_dir = Path(settings.LOCAL_LINKEDIN_BROWSER_PROFILE_DIR)
        self.timeout_ms = settings.LOCAL_LINKEDIN_BROWSER_TIMEOUT_MS
        self.login_wait_seconds = settings.LOCAL_LINKEDIN_LOGIN_WAIT_SECONDS

    def _gate(self, page) -> bool:  # type: ignore[no-untyped-def]
        if re.search(r"/(?:authwall|login|checkpoint|challenge)", page.url, re.I):
            return True
        try:
            return page.locator(
                'form[action*="login"], [data-test-id="authwall-form"], '
                '#captcha-internal, iframe[src*="captcha"]'
            ).count() > 0
        except Exception:
            return True

    @staticmethod
    def _has_session(context) -> bool:  # type: ignore[no-untyped-def]
        return any(
            cookie.get("name") == "li_at"
            for cookie in context.cookies("https://www.linkedin.com")
        )

    def _open(self, page, url: str) -> None:  # type: ignore[no-untyped-def]
        page.set_default_timeout(self.timeout_ms)
        page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
        page.wait_for_timeout(500)

    @staticmethod
    def _scroll_and_expand(page) -> None:  # type: ignore[no-untyped-def]
        page.evaluate(
            r"""async () => {
              const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
              for (let index = 0; index < 8; index += 1) {
                window.scrollBy(0, Math.max(620, window.innerHeight * 0.78));
                await sleep(220);
              }
              [...document.querySelectorAll('main button')].forEach((button) => {
                const label = (button.innerText || button.getAttribute('aria-label') || '').trim().toLowerCase();
                if (/^(?:…|\.\.\.)?\s*see more$|عرض المزيد|إظهار المزيد/.test(label)) button.click();
              });
              await sleep(350);
              window.scrollTo(0, 0);
            }"""
        )

    def _context(self, playwright):  # type: ignore[no-untyped-def]
        if not _BROWSER_LOCK.acquire(timeout=5):
            raise LocalBrowserBusy("The local LinkedIn browser is already being used.")
        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            return playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=False,
                viewport={"width": 1440, "height": 960},
                locale="en-US",
            )
        except Exception:
            _BROWSER_LOCK.release()
            raise

    @staticmethod
    def _close(context) -> None:  # type: ignore[no-untyped-def]
        try:
            context.close()
        except Exception:
            # Navigation may close the target page while LinkedIn redirects.
            # The collected/session result is still valid; never mask it with
            # a secondary browser-close error.
            pass
        finally:
            _BROWSER_LOCK.release()

    @staticmethod
    def _page(context):  # type: ignore[no-untyped-def]
        return context.pages[0] if context.pages else context.new_page()

    def prepare_session(self) -> str:
        """Open the dedicated browser and wait for the operator's manual login."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise LocalLinkedInError("Playwright is unavailable on this machine.") from exc

        context = None
        try:
            with sync_playwright() as playwright:
                context = self._context(playwright)
                page = self._page(context)
                destination = "https://www.linkedin.com/feed/"
                self._open(page, destination)
                if not self._has_session(context) or self._gate(page):
                    self._open(
                        page,
                        "https://www.linkedin.com/login?session_redirect="
                        + quote(destination, safe=""),
                    )
                    page.bring_to_front()
                    deadline = time.monotonic() + self.login_wait_seconds
                    while time.monotonic() < deadline:
                        if page.is_closed():
                            break
                        if self._has_session(context) and not self._gate(page):
                            return "LinkedIn session connected in the local browser."
                        time.sleep(1)
                    raise LocalLinkedInError("Sign-in was not completed in time.")
                return "LinkedIn session is already connected in the local browser."
        except LocalLinkedInError:
            raise
        except Exception as exc:
            detail = str(exc).strip() or repr(exc) or type(exc).__name__
            raise LocalLinkedInError(
                f"Could not open the local LinkedIn browser ({type(exc).__name__}): {detail}"
            ) from exc
        finally:
            if context is not None:
                self._close(context)

    def collect(self, url: str) -> dict:
        """Read a profile and its visible detail pages; stops on access limits."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise LocalLinkedInError("Playwright is unavailable on this machine.") from exc

        context = None
        try:
            with sync_playwright() as playwright:
                context = self._context(playwright)
                page = self._page(context)
                self._open(page, url)
                if self._gate(page):
                    return {
                        "source_url": url,
                        "collection_status": "access_limited",
                        "reason": "linkedin_access_restricted_or_signin_required",
                    }
                self._scroll_and_expand(page)
                data = page.evaluate(PROFILE_SCRIPT)
                if data.get("limited"):
                    return {
                        "source_url": url,
                        "collection_status": "access_limited",
                        "reason": "linkedin_access_restricted",
                    }
                for field, route in (
                    ("experience", "experience"),
                    ("education", "education"),
                    ("skills", "skills"),
                ):
                    self._open(page, f"{url.rstrip('/')}/details/{route}/")
                    if self._gate(page) or f"/details/{route}" not in page.url:
                        continue
                    self._scroll_and_expand(page)
                    items = page.evaluate(DETAIL_ITEMS_SCRIPT)
                    if items:
                        data[field] = items
                return {
                    "source_url": url,
                    "collection_status": "collected_visible_content",
                    "full_name": data.get("full_name", ""),
                    "headline": data.get("headline", ""),
                    "location": data.get("location", ""),
                    "about": data.get("about", ""),
                    "experience": data.get("experience", []),
                    "education": data.get("education", []),
                    "skills": data.get("skills", []),
                }
        except LocalLinkedInError:
            raise
        except Exception as exc:
            raise LocalLinkedInError(f"Local browser collection failed: {exc}") from exc
        finally:
            if context is not None:
                self._close(context)


def _worker_result(action: str, url: str | None = None):  # type: ignore[no-untyped-def]
    """Run Playwright outside Daphne's Windows selector event loop.

    Daphne selects an asyncio policy that cannot launch Playwright's subprocess
    driver on Windows. The worker starts in a normal Python process, where
    Chromium remains visible to the signed-in local operator.
    """
    environment = os.environ.copy()
    environment.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "LOCAL_LINKEDIN_BROWSER_PROFILE_DIR": str(
                settings.LOCAL_LINKEDIN_BROWSER_PROFILE_DIR
            ),
            "LOCAL_LINKEDIN_BROWSER_TIMEOUT_MS": str(
                settings.LOCAL_LINKEDIN_BROWSER_TIMEOUT_MS
            ),
            "LOCAL_LINKEDIN_LOGIN_WAIT_SECONDS": str(
                settings.LOCAL_LINKEDIN_LOGIN_WAIT_SECONDS
            ),
        }
    )
    command = [sys.executable, "-m", "core.local_linkedin_worker", action]
    if url:
        command.append(url)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            command,
            cwd=str(settings.BASE_DIR),
            env=environment,
            capture_output=True,
            text=True,
            timeout=settings.LOCAL_LINKEDIN_LOGIN_WAIT_SECONDS + 45,
            creationflags=creationflags,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LocalLinkedInError("The local LinkedIn browser did not respond in time.") from exc

    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        payload = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        detail = completed.stderr.strip() or "The local browser worker returned no result."
        raise LocalLinkedInError(detail) from exc
    if not payload.get("ok"):
        raise LocalLinkedInError(str(payload.get("message") or "Local browser action failed."))
    return payload["result"]


def prepare_local_session() -> str:
    return str(_worker_result("prepare"))


def collect_local_profile(url: str) -> dict:
    result = _worker_result("collect", url)
    if not isinstance(result, dict):
        raise LocalLinkedInError("The local browser returned an invalid profile result.")
    return result
