from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from .fixtures import fixture_items
from ..http_client import fetch_bytes
from ..normalize import normalize_date, normalize_text

FRESHNESS_DAYS = 90
PUBMED_DEFAULT_QUERY = "cancer OR oncology OR clinical trial"


API_SOURCE_NAMES = {
    "PubMed E-utilities",
    "ClinicalTrials.gov API v2",
}


def collect_api_fixtures() -> list[dict[str, object]]:
    return [item for item in fixture_items() if item["source_name"] in API_SOURCE_NAMES]


def collect_live_api_items(keyword: str | None = None, limit: int = 10) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for collector in (collect_pubmed, collect_clinicaltrials):
        try:
            items.extend(collector(keyword, limit))
        except Exception as exc:  # noqa: BLE001 - one source outage should not break collection.
            print(f"[api] skipped {collector.__name__}: {type(exc).__name__}: {exc}")
    return items


def collect_pubmed(keyword: str | None, limit: int) -> list[dict[str, object]]:
    params = {
        "db": "pubmed",
        "term": keyword or PUBMED_DEFAULT_QUERY,
        "retmode": "json",
        "retmax": str(limit * 10),
        "sort": "pub date",
    }
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urlencode(params)
    search = _fetch_json(search_url)
    ids = search.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    summary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?" + urlencode(
        {"db": "pubmed", "id": ",".join(ids), "retmode": "json"}
    )
    summary = _fetch_json(summary_url).get("result", {})
    abstracts = fetch_pubmed_abstracts([str(pmid) for pmid in ids])
    items = []
    for pmid in summary.get("uids", []):
        record = summary.get(pmid, {})
        title = normalize_text(record.get("title"))
        abstract = abstracts.get(str(pmid))
        published_at = _pubmed_date(record.get("epubdate") or record.get("pubdate") or record.get("sortpubdate"))
        if not title or not abstract or not is_recent_date(published_at):
            continue
        items.append(
            {
                "source_family": "pubmed",
                "source_name": "PubMed E-utilities",
                "external_key": pmid,
                "title": title,
                "summary": abstract,
                "published_at": published_at,
                "canonical_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                "pmid": pmid,
            }
        )
        if len(items) >= limit:
            break
    return items


def collect_clinicaltrials(keyword: str | None, limit: int) -> list[dict[str, object]]:
    params = {"pageSize": str(limit), "sort": "LastUpdatePostDate:desc"}
    if keyword:
        params["query.term"] = keyword
    url = "https://clinicaltrials.gov/api/v2/studies?" + urlencode(params)
    payload = _fetch_json(url)
    items = []
    for study in payload.get("studies", []):
        protocol = study.get("protocolSection", {})
        identification = protocol.get("identificationModule", {})
        description = protocol.get("descriptionModule", {})
        status = protocol.get("statusModule", {})
        nct_id = normalize_text(identification.get("nctId"))
        title = normalize_text(identification.get("briefTitle") or identification.get("officialTitle"))
        published_at = _ctgov_date(status.get("studyFirstPostDateStruct"))
        updated_at = _ctgov_date(status.get("lastUpdatePostDateStruct"))
        summary = normalize_text(description.get("briefSummary") or description.get("detailedDescription"))
        if not nct_id or not title or not summary or not is_recent_date(updated_at or published_at):
            continue
        items.append(
            {
                "source_family": "clinicaltrials",
                "source_name": "ClinicalTrials.gov API v2",
                "external_key": nct_id,
                "title": title,
                "summary": summary,
                "published_at": published_at,
                "updated_at": updated_at,
                "canonical_url": f"https://clinicaltrials.gov/study/{nct_id}",
                "nct_id": nct_id,
            }
        )
    return items



def fetch_pubmed_abstracts(pmids: list[str]) -> dict[str, str]:
    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + urlencode(
        {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}
    )
    response = fetch_bytes(url)
    root = ET.fromstring(response.body.decode("utf-8", errors="replace"))
    abstracts: dict[str, str] = {}
    for article in root.findall(".//PubmedArticle"):
        pmid = normalize_text(article.findtext(".//PMID"))
        parts = [_abstract_text(node) for node in article.findall(".//Abstract/AbstractText")]
        text = normalize_text(" ".join(part for part in parts if part))
        if pmid and text:
            abstracts[pmid] = text
    return abstracts


def _abstract_text(node: ET.Element) -> str | None:
    text = normalize_text("".join(node.itertext()))
    if not text:
        return None
    label = normalize_text(node.attrib.get("Label"))
    return f"{label}: {text}" if label else text


def is_recent_date(value: str | None, days: int = FRESHNESS_DAYS) -> bool:
    normalized = normalize_date(value)
    if not normalized:
        return False
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=days)
    try:
        item_date = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        return cutoff <= item_date <= now + timedelta(days=1)
    except ValueError:
        return False


def _fetch_json(url: str) -> dict[str, object]:
    response = fetch_bytes(url)
    return json.loads(response.body.decode("utf-8", errors="replace"))


def _ctgov_date(value: object) -> str | None:
    if isinstance(value, dict):
        return normalize_text(value.get("date"))
    return normalize_text(value)


def _pubmed_date(value: object) -> str | None:
    text = normalize_text(value)
    if not text:
        return None
    slash_match = re.search(r"(\d{4})/(\d{2})/(\d{2})", text)
    if slash_match:
        return f"{slash_match.group(1)}-{slash_match.group(2)}-{slash_match.group(3)}"
    match = re.search(r"(\d{4})(?: ([A-Z][a-z]{2}))?(?: (\d{1,2}))?", text)
    if not match:
        return text
    month_names = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
    year = int(match.group(1))
    month = month_names.get(match.group(2) or "Jan", 1)
    day = int(match.group(3) or 1)
    return f"{year:04d}-{month:02d}-{day:02d}"
