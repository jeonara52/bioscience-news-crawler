from __future__ import annotations

from pathlib import Path

from flask import Flask, abort, render_template, request

from .search import get_item, search_items
from .storage import connect


def create_app(db_path: str | Path) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = str(db_path)
    app.jinja_env.filters["kdate"] = format_korean_date

    @app.get("/")
    def index():
        query = request.args.get("q", "")
        with connect(app.config["DB_PATH"]) as conn:
            rows = search_items(conn, query, 100)
            total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        return render_template("index.html", query=query, rows=rows, total=total)

    @app.get("/items/<item_id>")
    def detail(item_id: str):
        with connect(app.config["DB_PATH"]) as conn:
            row = get_item(conn, item_id)
        if row is None:
            abort(404)
        return render_template("detail.html", row=row)

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


def format_korean_date(value: str | None) -> str:
    if not value:
        return "날짜 없음"
    date_part = value[:10]
    try:
        year, month, day = date_part.split("-")
    except ValueError:
        return value
    return f"{int(year)}년 {int(month)}월 {int(day)}일"
