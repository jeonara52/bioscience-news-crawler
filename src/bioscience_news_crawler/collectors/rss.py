from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urlencode

from .fixtures import fixture_items
from ..http_client import fetch_bytes
from ..normalize import normalize_text


RSS_SOURCE_NAMES = {
    "NCI Cancer.gov News RSS",
    "ScienceDaily Health & Medicine RSS",
    "ScienceDaily Cancer RSS",
    "Fierce Biotech RSS",
    "Fierce Pharma RSS",
    "Endpoints News RSS",
    "STAT News RSS",
}


def collect_rss_fixtures() -> list[dict[str, object]]:
    return [item for item in fixture_items() if item["source_name"] in RSS_SOURCE_NAMES]


def parse_rss_items(xml_text: str, source_family: str, source_name: str) -> list[dict[str, object]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, object]] = []
    for node in root.findall(".//item")[:20]:
        title = _clean_markup_text(node.findtext("title"))
        link = normalize_text(node.findtext("link"))
        guid = normalize_text(node.findtext("guid")) or link or title
        items.append(
            {
                "source_family": source_family,
                "source_name": source_name,
                "external_key": guid,
                "title": title,
                "summary": _clean_markup_text(node.findtext("description")),
                "published_at": normalize_text(node.findtext("pubDate")),
                "canonical_url": link,
            }
        )
    return items


def collect_live_rss_items(feeds: list[tuple[str, str, str]], keyword: str | None = None, limit: int = 10) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for source_family, source_name, url in feeds:
        feed_url = _keyword_url(url, keyword, source_family)
        try:
            response = fetch_bytes(feed_url)
            parsed = parse_feed_items(response.body.decode("utf-8", errors="replace"), source_family, source_name)
            if parsed:
                results.extend(parsed[:limit])
        except Exception as exc:  # noqa: BLE001 - smoke command records source availability instead of failing all.
            print(f"[rss] skipped {source_name}: {type(exc).__name__}: {exc}")
    return results


def parse_feed_items(xml_text: str, source_family: str, source_name: str) -> list[dict[str, object]]:
    root = ET.fromstring(xml_text)
    rss_items = parse_rss_items(xml_text, source_family, source_name)
    if rss_items:
        return rss_items
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    items: list[dict[str, object]] = []
    for node in root.findall(".//atom:entry", ns)[:20]:
        link = node.find("atom:link", ns)
        href = link.attrib.get("href") if link is not None else None
        title = normalize_text(node.findtext("atom:title", namespaces=ns))
        guid = normalize_text(node.findtext("atom:id", namespaces=ns)) or href or title
        items.append(
            {
                "source_family": source_family,
                "source_name": source_name,
                "external_key": guid,
                "title": title,
                "summary": normalize_text(node.findtext("atom:summary", namespaces=ns) or node.findtext("atom:content", namespaces=ns)),
                "published_at": normalize_text(node.findtext("atom:published", namespaces=ns) or node.findtext("atom:updated", namespaces=ns)),
                "updated_at": normalize_text(node.findtext("atom:updated", namespaces=ns)),
                "canonical_url": normalize_text(href),
            }
        )
    return [item for item in items if item.get("title")]


def _clean_markup_text(value: object | None) -> str | None:
    text = normalize_text(value)
    if not text:
        return None
    return normalize_text(re.sub(r"<[^>]+>", " ", text))


def _keyword_url(url: str, keyword: str | None, source_family: str) -> str:
    if not keyword:
        return url
    if source_family == "pubmed":
        return url + "?" + urlencode({"term": keyword})
    if source_family == "clinicaltrials":
        return "https://clinicaltrials.gov/search/rss?" + urlencode({"term": keyword})
    return url
