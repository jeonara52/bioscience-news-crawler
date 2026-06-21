from __future__ import annotations

import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import DEFAULT_USER_AGENT, REQUEST_TIMEOUT_SECONDS


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status: int
    body: bytes
    content_type: str | None


def fetch_bytes(url: str, user_agent: str = DEFAULT_USER_AGENT, timeout: int = REQUEST_TIMEOUT_SECONDS) -> HttpResponse:
    last_error: Exception | None = None
    for attempt in range(3):
        request = Request(url, headers={"User-Agent": user_agent, "Accept": "application/json, application/xml, text/xml, */*"})
        try:
            with urlopen(request, timeout=timeout) as response:  # noqa: S310 - URLs are controlled by source allowlist/CLI.
                return HttpResponse(url, response.status, response.read(), response.headers.get("Content-Type"))
        except HTTPError as exc:
            if exc.code == 429 or 500 <= exc.code < 600:
                last_error = exc
                time.sleep(1 + attempt)
                continue
            raise
        except URLError as exc:
            last_error = exc
            time.sleep(1 + attempt)
    if last_error:
        raise last_error
    raise RuntimeError(f"failed to fetch {url}")
