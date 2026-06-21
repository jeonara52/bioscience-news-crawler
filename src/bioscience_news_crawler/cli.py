from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from .collectors.api import collect_live_api_items
from .collectors.fixtures import fixture_items
from .collectors.rss import collect_live_rss_items
from .config import DEFAULT_DB_PATH, SOURCES
from .search import search_items
from .storage import clear_archive, connect, finish_fetch_run, init_db, migrate, start_fetch_run, upsert_fts, upsert_items
from .translation import translate_items
from .web import create_app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bioscience-news-crawler")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite DB path")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init-db")
    add_db_argument(init)
    collect = sub.add_parser("collect")
    add_db_argument(collect)
    collect.add_argument("--all", action="store_true", help="Collect from all configured sources")
    collect.add_argument("--query", help="Optional keyword for targeted API/RSS collection; omit for latest news")
    collect.add_argument("--limit", type=int, default=50, help="Maximum records per source")
    collect.add_argument("--replace", action="store_true", help="Clear existing archive items before collecting")
    fixtures = sub.add_parser("collect-fixtures")
    add_db_argument(fixtures)
    live = sub.add_parser("live-smoke")
    add_db_argument(live)
    live.add_argument("--keyword", default="oncology")
    search = sub.add_parser("search")
    add_db_argument(search)
    search.add_argument("--q", required=True)
    search.add_argument("--limit", type=int, default=20)
    backfill = sub.add_parser("translate-backfill")
    add_db_argument(backfill)
    backfill.add_argument("--limit", type=int, default=100, help="Maximum items to translate")
    backfill.add_argument("--force", action="store_true", help="Retranslate items even when Korean fields already exist")
    hermes = sub.add_parser("verify-hermes")
    add_db_argument(hermes)
    serve = sub.add_parser("serve")
    add_db_argument(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=5000)
    return parser


def add_db_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite DB path")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)
    if args.command == "init-db":
        init_db(db_path)
        print(f"initialized {db_path}")
        return 0
    if args.command == "collect-fixtures":
        count = collect_items(db_path, fixture_items(), "fixture", "fixture:all")
        print(f"stored {count} fixture items in {db_path}")
        return 0
    if args.command == "collect":
        feeds = enabled_rss_feeds()
        items = translate_items(collect_live_api_items(args.query, args.limit) + collect_live_rss_items(feeds, args.query, args.limit))
        request_label = f"collect:{args.query}" if args.query else "collect:latest"
        count = collect_items(db_path, items, "live", request_label, replace=args.replace)
        print(f"stored {count} live collected items in {db_path}")
        return 0
    if args.command == "live-smoke":
        feeds = enabled_rss_feeds()
        items = translate_items(collect_live_api_items(args.keyword, 1) + collect_live_rss_items(feeds, args.keyword, 1))
        count = collect_items(db_path, items, "live-smoke", f"live:{args.keyword}")
        print(f"stored {count} live-smoke records in {db_path}")
        return 0
    if args.command == "search":
        ensure_db(db_path)
        with connect(db_path) as conn:
            rows = search_items(conn, args.q, args.limit)
        for row in rows:
            print(f"{row['news_at']}\t{row['source_family']}\t{row['display_title']}\t{row['canonical_url'] or ''}")
        return 0
    if args.command == "translate-backfill":
        ensure_db(db_path)
        count = translate_backfill(db_path, args.limit, force=args.force)
        print(f"translated {count} existing items in {db_path}")
        return 0
    if args.command == "verify-hermes":
        ensure_db(db_path)
        verify_hermes(db_path)
        print(f"verified v_hermes_items contract for {db_path}")
        return 0
    if args.command == "serve":
        ensure_db(db_path)
        serve_app(db_path, args.host, args.port)
        return 0
    raise AssertionError(args.command)


def ensure_db(db_path: Path) -> None:
    if not db_path.exists():
        init_db(db_path)
    else:
        with connect(db_path) as conn:
            migrate(conn)


def enabled_rss_feeds() -> list[tuple[str, str, str]]:
    return [(source.family, source.name, source.url) for source in SOURCES if source.kind == "rss" and source.enabled]


def collect_items(db_path: Path, items: list[dict[str, object]], raw_format: str, request_url: str, replace: bool = False) -> int:
    with connect(db_path) as conn:
        migrate(conn)
        if replace:
            clear_archive(conn)
        fetch_run_id = start_fetch_run(conn, "collection", "Bioscience News Collection", request_url)
        try:
            count = upsert_items(conn, items, fetch_run_id, raw_format)
            finish_fetch_run(conn, fetch_run_id, "ok")
            return count
        except Exception as exc:
            finish_fetch_run(conn, fetch_run_id, "error", error_summary=str(exc))
            raise


def translate_backfill(db_path: Path, limit: int, force: bool = False) -> int:
    with connect(db_path) as conn:
        where_clause = "1 = 1" if force else "title_ko IS NULL OR (summary IS NOT NULL AND summary_ko IS NULL)"
        rows = list(
            conn.execute(
                f"""
                SELECT item_id, source_family, source_name, title, summary,
                       NULL AS title_ko,
                       NULL AS summary_ko
                FROM items
                WHERE {where_clause}
                ORDER BY latest_at DESC
                LIMIT ?
                """,
                (limit,),
            )
        )
        translated = translate_items([dict(row) for row in rows])
        count = 0
        for item in translated:
            if item.get("title_ko") or item.get("summary_ko"):
                conn.execute(
                    """
                    UPDATE items
                    SET title_ko = ?,
                        summary_ko = ?,
                        updated_in_archive_at = CURRENT_TIMESTAMP
                    WHERE item_id = ?
                    """,
                    (item.get("title_ko"), item.get("summary_ko"), item["item_id"]),
                )
                row = conn.execute("SELECT * FROM items WHERE item_id = ?", (item["item_id"],)).fetchone()
                if row:
                    upsert_fts(conn, item["item_id"], dict(row))
                count += 1
        return count


class QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def serve_app(db_path: Path, host: str, port: int) -> None:
    app = create_app(db_path)
    with make_server(host, port, app, handler_class=QuietRequestHandler) as server:
        actual_host, actual_port = server.server_address[:2]
        print(f"Serving bioscience news app at http://{actual_host}:{actual_port}", flush=True)
        server.serve_forever()


def verify_hermes(db_path: Path) -> None:
    required = [
        "contract_version",
        "item_id",
        "source_family",
        "source_name",
        "title",
        "title_ko",
        "display_title",
        "summary",
        "summary_ko",
        "display_summary",
        "detail_ko",
        "published_at",
        "updated_at",
        "latest_at",
        "canonical_url",
        "doi",
        "pmid",
        "pmcid",
        "nct_id",
        "keywords_text",
        "fetched_at",
    ]
    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM v_hermes_items ORDER BY latest_at DESC LIMIT 1").fetchone()
        columns = [info[1] for info in conn.execute("PRAGMA table_info(v_hermes_items)")]
        missing = [column for column in required if column not in columns]
        if missing:
            raise RuntimeError(f"missing hermes columns: {', '.join(missing)}")
        if row and row["contract_version"] != "current":
            raise RuntimeError("unexpected contract_version")
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
