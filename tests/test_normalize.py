from __future__ import annotations

from bioscience_news_crawler.normalize import normalize_date, normalize_url


def test_normalize_rfc822_date():
    assert normalize_date("Fri, 24 Apr 2026 12:00:00 GMT") == "2026-04-24T12:00:00Z"


def test_normalize_url_removes_fragment_and_lowercases_host():
    assert normalize_url("HTTPS://Example.COM/path/#section") == "https://example.com/path"
