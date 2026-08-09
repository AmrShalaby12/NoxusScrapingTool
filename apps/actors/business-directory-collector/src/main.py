import asyncio
import ipaddress
import json
import os
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup


def validate_url(raw_url: str, domains: set[str]) -> None:
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public http(s) URLs are supported")
    host = parsed.hostname.lower().rstrip(".")
    if not any(host == domain or host.endswith(f".{domain}") for domain in domains):
        raise ValueError("URL host is not in the configured allowlist")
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


def visible_record(url: str, html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    name = soup.find("h1") or soup.find("title")
    telephone = soup.select_one('a[href^="tel:"]')
    website = soup.select_one('a[href^="http"]')
    address = soup.select_one('[itemprop="address"], address')
    return {
        "source_url": url,
        "name": name.get_text(" ", strip=True) if name else None,
        "phone": telephone.get_text(" ", strip=True) if telephone else None,
        "website": website.get("href") if website else None,
        "address": address.get_text(" ", strip=True) if address else None,
    }


async def main() -> int:
    actor_input = json.loads(os.environ.get("ACTOR_INPUT", "{}"))
    domains = {
        domain.lower().strip() for domain in actor_input.get("allowed_domains", [])
    }
    delay = max(1000, int(actor_input.get("request_delay_ms", 2000))) / 1000
    output = Path(os.environ["DATASET_PATH"])
    output.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(
        headers={
            "User-Agent": "NoxusScrapeCloud/0.1 (+https://noxus.local/compliance)"
        },
        follow_redirects=False,
        timeout=30,
    ) as client:
        with output.open("w", encoding="utf-8") as stream:
            for url in actor_input.get("urls", []):
                try:
                    validate_url(url, domains)
                    response = await client.get(url)
                    response.raise_for_status()
                    stream.write(json.dumps(visible_record(url, response.text)) + "\n")
                    print(
                        json.dumps(
                            {
                                "level": "info",
                                "message": "Collected public directory page",
                                "url": url,
                                "status": response.status_code,
                            }
                        ),
                        flush=True,
                    )
                except Exception as exc:
                    print(
                        json.dumps(
                            {
                                "level": "warning",
                                "message": "Skipped directory page",
                                "url": url,
                                "error": str(exc),
                            }
                        ),
                        flush=True,
                    )
                await asyncio.sleep(delay)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
