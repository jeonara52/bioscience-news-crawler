from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterable

from .config import SOURCES
from .normalize import (
    item_identity,
    latest_date,
    make_keywords_text,
    normalize_date,
    normalize_identifier,
    normalize_text,
    normalize_url,
    stable_hash,
    utc_now,
)

SCHEMA_VERSION = "20260426_002"
FRESHNESS_DAYS = 90
MIN_SUMMARY_CHARS = 80


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str | Path) -> None:
    with connect(db_path) as conn:
        migrate(conn)


def migrate(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sources (
            source_id TEXT PRIMARY KEY,
            source_family TEXT NOT NULL,
            source_name TEXT NOT NULL,
            endpoint_url TEXT NOT NULL,
            kind TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            skip_reason TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fetch_runs (
            fetch_run_id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            request_url TEXT,
            http_status INTEGER,
            error_summary TEXT,
            FOREIGN KEY(source_id) REFERENCES sources(source_id)
        );
        CREATE TABLE IF NOT EXISTS source_records (
            source_record_id TEXT PRIMARY KEY,
            fetch_run_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            external_key TEXT NOT NULL,
            raw_payload TEXT NOT NULL,
            raw_format TEXT NOT NULL,
            source_url TEXT,
            parse_status TEXT NOT NULL,
            parse_error TEXT,
            fetched_at TEXT NOT NULL,
            item_id TEXT,
            UNIQUE(source_id, external_key),
            FOREIGN KEY(fetch_run_id) REFERENCES fetch_runs(fetch_run_id),
            FOREIGN KEY(source_id) REFERENCES sources(source_id)
        );
        CREATE TABLE IF NOT EXISTS items (
            item_id TEXT PRIMARY KEY,
            identity_key TEXT NOT NULL UNIQUE,
            source_family TEXT NOT NULL,
            source_name TEXT NOT NULL,
            title TEXT NOT NULL,
            title_ko TEXT,
            summary TEXT,
            summary_ko TEXT,
            detail_ko TEXT,
            published_at TEXT,
            updated_at TEXT,
            latest_at TEXT NOT NULL,
            canonical_url TEXT,
            doi TEXT,
            pmid TEXT,
            pmcid TEXT,
            nct_id TEXT,
            keywords_text TEXT,
            fetched_at TEXT NOT NULL,
            updated_in_archive_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS item_identifiers (
            item_id TEXT NOT NULL,
            identifier_type TEXT NOT NULL,
            identifier_value TEXT NOT NULL,
            PRIMARY KEY(item_id, identifier_type, identifier_value),
            FOREIGN KEY(item_id) REFERENCES items(item_id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS item_links (
            item_id TEXT NOT NULL,
            link_url TEXT NOT NULL,
            link_label TEXT,
            PRIMARY KEY(item_id, link_url),
            FOREIGN KEY(item_id) REFERENCES items(item_id) ON DELETE CASCADE
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
            item_id UNINDEXED,
            title,
            summary,
            keywords_text,
            source_name
        );
        DROP VIEW IF EXISTS v_hermes_items;
        CREATE VIEW v_hermes_items AS
        SELECT
            'current' AS contract_version,
            item_id,
            source_family,
            source_name,
            title,
            title_ko,
            COALESCE(title_ko, title) AS display_title,
            summary,
            summary_ko,
            COALESCE(summary_ko, summary) AS display_summary,
            detail_ko,
            published_at,
            updated_at,
            latest_at,
            canonical_url,
            doi,
            pmid,
            pmcid,
            nct_id,
            keywords_text,
            fetched_at
        FROM items;
        """
    )
    ensure_item_columns(conn)
    conn.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
        (SCHEMA_VERSION, utc_now()),
    )
    upsert_sources(conn)


def ensure_item_columns(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(items)")}
    additions = {
        "title_ko": "TEXT",
        "summary_ko": "TEXT",
        "detail_ko": "TEXT",
    }
    for column, definition in additions.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE items ADD COLUMN {column} {definition}")


def upsert_sources(conn: sqlite3.Connection) -> None:
    now = utc_now()
    for source in SOURCES:
        source_id = f"{source.family}:{source.name}"
        conn.execute(
            """
            INSERT INTO sources(source_id, source_family, source_name, endpoint_url, kind, enabled, skip_reason, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
                endpoint_url=excluded.endpoint_url,
                kind=excluded.kind,
                enabled=excluded.enabled,
                skip_reason=excluded.skip_reason,
                updated_at=excluded.updated_at
            """,
            (source_id, source.family, source.name, source.url, source.kind, int(source.enabled), source.skip_reason, now),
        )


def clear_archive(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM items_fts")
    conn.execute("DELETE FROM item_links")
    conn.execute("DELETE FROM item_identifiers")
    conn.execute("DELETE FROM source_records")
    conn.execute("DELETE FROM items")
    conn.execute("DELETE FROM fetch_runs")


def start_fetch_run(conn: sqlite3.Connection, source_family: str, source_name: str, request_url: str | None = None) -> str:
    source_id = f"{source_family}:{source_name}"
    fetch_run_id = stable_hash(source_id, request_url, utc_now())
    conn.execute(
        """
        INSERT INTO fetch_runs(fetch_run_id, source_id, status, started_at, request_url)
        VALUES (?, ?, 'running', ?, ?)
        """,
        (fetch_run_id, source_id, utc_now(), request_url),
    )
    return fetch_run_id


def finish_fetch_run(
    conn: sqlite3.Connection,
    fetch_run_id: str,
    status: str = "ok",
    http_status: int | None = None,
    error_summary: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE fetch_runs
        SET status = ?, finished_at = ?, http_status = ?, error_summary = ?
        WHERE fetch_run_id = ?
        """,
        (status, utc_now(), http_status, error_summary, fetch_run_id),
    )


def record_parse_error(
    conn: sqlite3.Connection,
    fetch_run_id: str,
    source_family: str,
    source_name: str,
    external_key: str,
    raw_payload: object,
    raw_format: str,
    error: str,
) -> None:
    now = utc_now()
    source_id = f"{source_family}:{source_name}"
    conn.execute(
        """
        INSERT OR REPLACE INTO source_records(
            source_record_id, fetch_run_id, source_id, external_key, raw_payload, raw_format,
            parse_status, parse_error, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'error', ?, ?)
        """,
        (
            stable_hash(source_id, external_key),
            fetch_run_id,
            source_id,
            external_key,
            json.dumps(raw_payload, ensure_ascii=False, sort_keys=True),
            raw_format,
            error[:500],
            now,
        ),
    )


def upsert_items(conn: sqlite3.Connection, items: Iterable[dict[str, object]], fetch_run_id: str, raw_format: str) -> int:
    count = 0
    for raw_item in items:
        item = normalize_item(raw_item)
        if not item.get("title") or not is_displayable_item(item):
            record_parse_error(
                conn,
                fetch_run_id,
                str(raw_item.get("source_family", "unknown")),
                str(raw_item.get("source_name", "unknown")),
                str(raw_item.get("external_key") or stable_hash(raw_item)),
                raw_item,
                raw_format,
                "not_displayable",
            )
            continue
        identity_key = item_identity(item)
        item_id = stable_hash(identity_key)
        item["item_id"] = item_id
        item["identity_key"] = identity_key
        conn.execute(
            """
            INSERT INTO items(
                item_id, identity_key, source_family, source_name, title, title_ko, summary, summary_ko,
                detail_ko, published_at, updated_at, latest_at, canonical_url, doi, pmid, pmcid, nct_id, keywords_text,
                fetched_at, updated_in_archive_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(identity_key) DO UPDATE SET
                source_name=excluded.source_name,
                title=excluded.title,
                title_ko=COALESCE(excluded.title_ko, items.title_ko),
                summary=COALESCE(excluded.summary, items.summary),
                summary_ko=COALESCE(excluded.summary_ko, items.summary_ko),
                detail_ko=COALESCE(excluded.detail_ko, items.detail_ko),
                updated_at=COALESCE(excluded.updated_at, items.updated_at),
                latest_at=MAX(items.latest_at, excluded.latest_at),
                canonical_url=COALESCE(excluded.canonical_url, items.canonical_url),
                doi=COALESCE(excluded.doi, items.doi),
                pmid=COALESCE(excluded.pmid, items.pmid),
                pmcid=COALESCE(excluded.pmcid, items.pmcid),
                nct_id=COALESCE(excluded.nct_id, items.nct_id),
                keywords_text=excluded.keywords_text,
                fetched_at=excluded.fetched_at,
                updated_in_archive_at=excluded.updated_in_archive_at
            """,
            (
                item_id,
                identity_key,
                item["source_family"],
                item["source_name"],
                item["title"],
                item.get("title_ko"),
                item.get("summary"),
                item.get("summary_ko"),
                item.get("detail_ko"),
                item.get("published_at"),
                item.get("updated_at"),
                item["latest_at"],
                item.get("canonical_url"),
                item.get("doi"),
                item.get("pmid"),
                item.get("pmcid"),
                item.get("nct_id"),
                item.get("keywords_text"),
                item["fetched_at"],
                utc_now(),
            ),
        )
        stored = conn.execute("SELECT item_id FROM items WHERE identity_key = ?", (identity_key,)).fetchone()
        stored_item_id = stored["item_id"] if stored else item_id
        upsert_source_record(conn, fetch_run_id, stored_item_id, item, raw_item, raw_format)
        upsert_identifiers(conn, stored_item_id, item)
        upsert_fts(conn, stored_item_id, item)
        count += 1
    return count


def is_displayable_item(item: dict[str, object]) -> bool:
    summary = normalize_text(item.get("summary")) or ""
    summary_ko = normalize_text(item.get("summary_ko")) or ""
    if len(summary) < MIN_SUMMARY_CHARS:
        return False
    if "생략" in summary_ko:
        return False
    if summary.casefold() in {"kidney international", "cancer biology & therapy", "gut microbes", "hematology (amsterdam, netherlands)"}:
        return False
    latest = normalize_date(item.get("latest_at"))
    if not latest:
        return False
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=FRESHNESS_DAYS)
    try:
        item_date = datetime.fromisoformat(latest.replace("Z", "+00:00"))
        return cutoff <= item_date <= now + timedelta(days=1)
    except ValueError:
        return False


def normalize_item(raw: dict[str, object]) -> dict[str, object]:
    fetched_at = normalize_date(raw.get("fetched_at")) or utc_now()
    published_at = normalize_date(raw.get("published_at"))
    updated_at = normalize_date(raw.get("updated_at"))
    item = {
        "source_family": normalize_text(raw.get("source_family")) or "unknown",
        "source_name": normalize_text(raw.get("source_name")) or "Unknown",
        "title": normalize_text(raw.get("title")) or "",
        "title_ko": normalize_text(raw.get("title_ko")),
        "summary": normalize_text(raw.get("summary")),
        "summary_ko": normalize_text(raw.get("summary_ko")),
        "detail_ko": normalize_text(raw.get("detail_ko")),
        "published_at": published_at,
        "updated_at": updated_at,
        "latest_at": latest_date(updated_at, published_at, fetched_at),
        "canonical_url": normalize_url(raw.get("canonical_url")),
        "doi": normalize_identifier(raw.get("doi")),
        "pmid": normalize_identifier(raw.get("pmid")),
        "pmcid": normalize_identifier(raw.get("pmcid")),
        "nct_id": normalize_identifier(raw.get("nct_id")),
        "fetched_at": fetched_at,
    }
    item["keywords_text"] = make_keywords_text(item)
    return item


def upsert_source_record(
    conn: sqlite3.Connection,
    fetch_run_id: str,
    item_id: str,
    item: dict[str, object],
    raw_item: dict[str, object],
    raw_format: str,
) -> None:
    source_id = f"{item['source_family']}:{item['source_name']}"
    external_key = str(raw_item.get("external_key") or item.get("doi") or item.get("pmid") or item.get("nct_id") or item_id)
    conn.execute(
        """
        INSERT INTO source_records(
            source_record_id, fetch_run_id, source_id, external_key, raw_payload, raw_format,
            source_url, parse_status, fetched_at, item_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'ok', ?, ?)
        ON CONFLICT(source_id, external_key) DO UPDATE SET
            fetch_run_id=excluded.fetch_run_id,
            raw_payload=excluded.raw_payload,
            source_url=excluded.source_url,
            parse_status='ok',
            parse_error=NULL,
            fetched_at=excluded.fetched_at,
            item_id=excluded.item_id
        """,
        (
            stable_hash(source_id, external_key),
            fetch_run_id,
            source_id,
            external_key,
            json.dumps(raw_item, ensure_ascii=False, sort_keys=True),
            raw_format,
            item.get("canonical_url"),
            item["fetched_at"],
            item_id,
        ),
    )
    if item.get("canonical_url"):
        conn.execute(
            "INSERT OR IGNORE INTO item_links(item_id, link_url, link_label) VALUES (?, ?, ?)",
            (item_id, item["canonical_url"], "canonical"),
        )


def upsert_identifiers(conn: sqlite3.Connection, item_id: str, item: dict[str, object]) -> None:
    for key in ("doi", "pmid", "pmcid", "nct_id"):
        value = item.get(key)
        if value:
            conn.execute(
                "INSERT OR IGNORE INTO item_identifiers(item_id, identifier_type, identifier_value) VALUES (?, ?, ?)",
                (item_id, key, value),
            )


def upsert_fts(conn: sqlite3.Connection, item_id: str, item: dict[str, object]) -> None:
    conn.execute("DELETE FROM items_fts WHERE item_id = ?", (item_id,))
    conn.execute(
        "INSERT INTO items_fts(item_id, title, summary, keywords_text, source_name) VALUES (?, ?, ?, ?, ?)",
        (
            item_id,
            item.get("title_ko") or item.get("title"),
            item.get("summary_ko") or item.get("summary"),
            item.get("keywords_text"),
            item.get("source_name"),
        ),
    )
