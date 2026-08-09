import asyncio
import ipaddress
import json
import os
import socket
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx


def assert_public_url(raw_url: str) -> None:
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public http(s) URLs are supported")
    if parsed.hostname.lower() in {"localhost", "metadata.google.internal"}:
        raise ValueError("Local and metadata hosts are blocked")
    for result in socket.getaddrinfo(parsed.hostname, None):
        address = ipaddress.ip_address(result[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
        ):
            raise ValueError("Private and reserved networks are blocked")


def select_path(value, path: str):
    current = value
    for part in filter(None, path.split(".")):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
    return current


def with_page(url: str, parameter: str, page: int) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query))
    query[parameter] = str(page)
    return urlunparse(parsed._replace(query=urlencode(query)))


async def main() -> int:
    actor_input = json.loads(os.environ.get("ACTOR_INPUT", "{}"))
    headers = json.loads(os.environ.get("ACTOR_SECRET_HEADERS", "{}"))
    delay = max(250, int(actor_input.get("request_delay_ms", 1000))) / 1000
    pagination = actor_input.get("pagination") or {}
    page_parameter = pagination.get("page_param")
    page_start = int(pagination.get("start", 1))
    page_count = min(100, int(pagination.get("max_pages", 1))) if page_parameter else 1
    output = Path(os.environ["DATASET_PATH"])
    output.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(
        headers={
            "User-Agent": "NoxusScrapeCloud/0.1 (+https://noxus.local/compliance)",
            **headers,
        },
        follow_redirects=False,
        timeout=30,
    ) as client:
        with output.open("w", encoding="utf-8") as stream:
            for raw_url in actor_input.get("urls", []):
                for page in range(page_start, page_start + page_count):
                    url = (
                        with_page(raw_url, page_parameter, page)
                        if page_parameter
                        else raw_url
                    )
                    try:
                        assert_public_url(url)
                        response = await client.get(url)
                        response.raise_for_status()
                        selected = select_path(
                            response.json(), actor_input.get("json_path", "")
                        )
                        records = selected if isinstance(selected, list) else [selected]
                        for record in records:
                            if record is not None:
                                stream.write(
                                    json.dumps({"source_url": url, "data": record})
                                    + "\n"
                                )
                        print(
                            json.dumps(
                                {
                                    "level": "info",
                                    "message": "Collected JSON endpoint",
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
                                    "message": "Skipped JSON endpoint",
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
