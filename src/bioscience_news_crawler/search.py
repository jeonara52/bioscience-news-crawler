from __future__ import annotations

import re
import sqlite3


def search_items(conn: sqlite3.Connection, query: str | None = None, limit: int = 50) -> list[sqlite3.Row]:
    q = (query or "").strip()
    if not q:
        return list(conn.execute(f"{_select_items()} ORDER BY news_at DESC LIMIT ?", (limit,)))
    fts_query = " ".join(re.findall(r"[\w가-힣.-]+", q))
    if fts_query:
        try:
            return list(
                conn.execute(
                    f"""
                    {_select_items("items")}
                    JOIN items_fts f ON f.item_id = v.item_id
                    WHERE items_fts MATCH ?
                    ORDER BY news_at DESC
                    LIMIT ?
                    """,
                    (fts_query, limit),
                )
            )
        except sqlite3.OperationalError:
            pass
    like = f"%{q}%"
    return list(
        conn.execute(
            f"""
            {_select_items()}
            WHERE title LIKE ?
               OR summary LIKE ?
               OR keywords_text LIKE ?
               OR title_ko LIKE ?
               OR summary_ko LIKE ?
               OR detail_ko LIKE ?
            ORDER BY news_at DESC
            LIMIT ?
            """,
            (like, like, like, like, like, like, limit),
        )
    )


def get_item(conn: sqlite3.Connection, item_id: str) -> sqlite3.Row | None:
    return conn.execute(f"{_select_items()} WHERE item_id = ?", (item_id,)).fetchone()


def _select_items(table: str = "items") -> str:
    alias = "v" if table == "items" else table
    from_clause = f"FROM {table} {alias}"
    return f"""
        SELECT
            {alias}.item_id,
            {alias}.source_family,
            {alias}.source_name,
            {alias}.title,
            {alias}.title_ko,
            COALESCE({alias}.title_ko, {alias}.title) AS display_title,
            {alias}.summary,
            {alias}.summary_ko,
            COALESCE({alias}.summary_ko, {alias}.summary) AS display_summary,
            {alias}.detail_ko,
            {alias}.published_at,
            {alias}.updated_at,
            {alias}.latest_at,
            COALESCE({alias}.published_at, {alias}.latest_at) AS news_at,
            {alias}.canonical_url,
            {alias}.doi,
            {alias}.pmid,
            {alias}.pmcid,
            {alias}.nct_id,
            {alias}.keywords_text,
            {alias}.fetched_at
        {from_clause}
    """
