import asyncio
import ipaddress
import json
import os
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None


def assert_public_url(raw_url: str) -> None:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Only public http(s) URLs are supported")
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
        raise ValueError("Local and metadata hosts are blocked")
    for result in socket.getaddrinfo(host, None):
        address = ipaddress.ip_address(result[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
        ):
            raise ValueError("Private and reserved networks are blocked")


async def optional_attribute(page, selector: str, attribute: str):
    locator = page.locator(selector)
    if await locator.count() == 0:
        return None
    return await locator.first.get_attribute(attribute)


async def collect(url: str, browser) -> dict:
    assert_public_url(url)
    page = await browser.new_page(
        user_agent="NoxusScrapeCloud/0.1 (+https://noxus.local/compliance)"
    )
    started = time.perf_counter()
    response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    timing_ms = round((time.perf_counter() - started) * 1000)
    title = await page.title()
    description = await optional_attribute(page, 'meta[name="description"]', "content")
    canonical = await optional_attribute(page, 'link[rel="canonical"]', "href")
    favicon = await optional_attribute(page, 'link[rel~="icon"]', "href")
    og = {}
    for element in await page.locator('meta[property^="og:"]').all():
        key = await element.get_attribute("property")
        value = await element.get_attribute("content")
        if key and value:
            og[key] = value
    await page.close()
    return {
        "url": url,
        "title": title,
        "description": description,
        "canonical_url": canonical,
        "favicon": favicon,
        "open_graph": og,
        "status_code": response.status if response else None,
        "response_timing_ms": timing_ms,
    }


async def collect_without_browser(url: str) -> dict:
    """Portable development fallback when the Playwright runtime is unavailable."""
    import httpx
    from bs4 import BeautifulSoup

    assert_public_url(url)
    started = time.perf_counter()
    async with httpx.AsyncClient(
        headers={
            "User-Agent": "NoxusScrapeCloud/0.1 (+https://noxus.local/compliance)"
        },
        follow_redirects=False,
        timeout=30,
    ) as client:
        response = await client.get(url)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    def attribute(selector, name):
        node = soup.select_one(selector)
        return node.get(name) if node else None

    og = {
        node.get("property"): node.get("content")
        for node in soup.select('meta[property^="og:"]')
        if node.get("property") and node.get("content")
    }
    return {
        "url": url,
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "description": attribute('meta[name="description"]', "content"),
        "canonical_url": attribute('link[rel="canonical"]', "href"),
        "favicon": attribute('link[rel~="icon"]', "href"),
        "open_graph": og,
        "status_code": response.status_code,
        "response_timing_ms": round((time.perf_counter() - started) * 1000),
    }


async def main() -> int:
    actor_input = json.loads(os.environ.get("ACTOR_INPUT", "{}"))
    urls = actor_input.get("urls", [])[: actor_input.get("max_pages", 10)]
    delay = max(250, int(actor_input.get("request_delay_ms", 1000))) / 1000
    output = Path(os.environ["DATASET_PATH"])
    output.parent.mkdir(parents=True, exist_ok=True)
    browser = None
    if async_playwright:
        playwright = await async_playwright().start()
        browser = await playwright.chromium.launch()
    with output.open("w", encoding="utf-8") as stream:
        for url in urls:
            try:
                result = (
                    await collect(url, browser)
                    if browser
                    else await collect_without_browser(url)
                )
                stream.write(json.dumps(result) + "\n")
                print(
                    json.dumps(
                        {"level": "info", "message": "Collected metadata", "url": url}
                    ),
                    flush=True,
                )
            except Exception as exc:
                print(
                    json.dumps(
                        {
                            "level": "warning",
                            "message": "Skipped URL",
                            "url": url,
                            "error": str(exc),
                        }
                    ),
                    flush=True,
                )
            await asyncio.sleep(delay)
    if browser:
        await browser.close()
        await playwright.stop()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
