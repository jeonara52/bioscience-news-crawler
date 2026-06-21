from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit, urlunsplit


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_text(value: object | None) -> str | None:
    if value is None:
        return None
    text = unescape(str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def normalize_identifier(value: object | None) -> str | None:
    text = normalize_text(value)
    return text.lower() if text else None


def normalize_url(value: object | None) -> str | None:
    text = normalize_text(value)
    if not text:
        return None
    parsed = urlsplit(text)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or parsed.path
    return urlunsplit((scheme, netloc, path, parsed.query, ""))


def normalize_date(value: object | None) -> str | None:
    text = normalize_text(value)
    if not text:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = _parse_date_text(text)
    if dt is None:
        return text[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text[:10]) else None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_date_text(text: str) -> datetime | None:
    variants = [text, text.replace("Z", "+00:00")]
    for variant in variants:
        try:
            return datetime.fromisoformat(variant)
        except ValueError:
            pass
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def latest_date(updated_at: str | None, published_at: str | None, fetched_at: str) -> str:
    return updated_at or published_at or fetched_at


def stable_hash(*parts: object | None) -> str:
    material = "\x1f".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def normalized_title_key(title: str | None) -> str:
    text = normalize_text(title) or ""
    return re.sub(r"[^a-z0-9가-힣]+", " ", text.lower()).strip()


def item_identity(item: dict[str, object]) -> str:
    for key in ("doi", "pmid", "pmcid", "nct_id"):
        value = normalize_identifier(item.get(key))
        if value:
            return f"{key}:{value}"
    url = normalize_url(item.get("canonical_url"))
    if url:
        return f"url:{stable_hash(url)}"
    return "title:" + stable_hash(
        item.get("source_family"),
        normalized_title_key(item.get("title")),  # type: ignore[arg-type]
        item.get("published_at"),
    )


def make_keywords_text(item: dict[str, object]) -> str:
    parts = [
        item.get("title_ko"),
        item.get("title"),
        item.get("summary_ko"),
        item.get("summary"),
        item.get("detail_ko"),
        item.get("source_family"),
        item.get("source_name"),
        item.get("doi"),
        item.get("pmid"),
        item.get("pmcid"),
        item.get("nct_id"),
    ]
    return " ".join(part for part in (normalize_text(p) for p in parts) if part)
