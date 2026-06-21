from __future__ import annotations

import sqlite3

from bioscience_news_crawler.cli import collect_items, translate_backfill, verify_hermes
from bioscience_news_crawler.collectors.fixtures import fixture_items
from bioscience_news_crawler.search import search_items
from bioscience_news_crawler.storage import connect, init_db


def test_fixture_collection_searches_news_date_first(tmp_path):
    db_path = tmp_path / "fixture.db"
    init_db(db_path)
    count = collect_items(db_path, fixture_items(), "fixture", "pytest")
    assert count == 3

    with connect(db_path) as conn:
        rows = search_items(conn, "oncology", 20)

    assert rows
    news_values = [row["news_at"] for row in rows]
    assert news_values == sorted(news_values, reverse=True)
    assert any(row["source_family"] == "professional_news" for row in rows)


def test_hermes_view_contract_plain_sqlite(tmp_path):
    db_path = tmp_path / "hermes.db"
    collect_items(db_path, fixture_items(), "fixture", "pytest")

    verify_hermes(db_path)
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT contract_version, item_id, source_family, display_title, latest_at
            FROM v_hermes_items
            ORDER BY latest_at DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()

    assert row is not None
    assert row[0] == "current"


def test_translate_backfill_updates_existing_untranslated_items(tmp_path, monkeypatch):
    db_path = tmp_path / "backfill.db"
    item = {
        "source_family": "pubmed",
        "source_name": "PubMed E-utilities",
        "external_key": "pubmed-untranslated",
        "title": "Cancer trial update",
        "summary": "A new biomarker study was published with enough abstract detail to explain the clinical relevance, research context, and why the result belongs in a readable news feed.",
        "published_at": "2026-04-01",
    }
    collect_items(db_path, [item], "fixture", "pytest")
    monkeypatch.setattr(
        "bioscience_news_crawler.cli.translate_items",
        lambda items: [dict(items[0], title_ko="암 임상 업데이트", summary_ko="새 바이오마커 연구가 발표되었습니다.")],
    )

    count = translate_backfill(db_path, 10)

    with connect(db_path) as conn:
        row = conn.execute("SELECT title_ko, summary_ko FROM items").fetchone()
        rows = search_items(conn, "바이오마커", 10)

    assert count == 1
    assert row["title_ko"] == "암 임상 업데이트"
    assert row["summary_ko"] == "새 바이오마커 연구가 발표되었습니다."
    assert rows


def test_raw_records_preserved_when_duplicate_doi_merges(tmp_path):
    db_path = tmp_path / "dedupe.db"
    duplicate_a = {
        "source_family": "pubmed",
        "source_name": "PubMed E-utilities",
        "external_key": "crossref-dupe",
        "title": "Duplicate DOI source A",
        "summary": "This duplicate fixture contains enough readable abstract-like context to pass the news display quality gate while preserving DOI deduplication behavior.",
        "published_at": "2026-04-01",
        "doi": "10.5555/dupe",
    }
    duplicate_b = {
        "source_family": "clinicaltrials",
        "source_name": "ClinicalTrials.gov API v2",
        "external_key": "biorxiv-dupe",
        "title": "Duplicate DOI source B",
        "summary": "This second duplicate fixture also has enough readable content for display filtering and should merge into the existing DOI identity.",
        "published_at": "2026-04-02",
        "doi": "10.5555/dupe",
    }

    collect_items(db_path, [duplicate_a, duplicate_b], "fixture", "pytest")

    with connect(db_path) as conn:
        item_count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        record_count = conn.execute("SELECT COUNT(*) FROM source_records").fetchone()[0]

    assert item_count == 1
    assert record_count == 2
