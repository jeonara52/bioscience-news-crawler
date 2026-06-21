.PHONY: help sync sync-test init-db ollama collect refresh collect-query backfill search serve hermes test quality clean

DB ?= data/news.db
LIMIT ?= 50
QUERY ?= oncology
HOST ?= 127.0.0.1
PORT ?= 5000

help:
	@printf "Bioscience News Crawler commands\n"
	@printf "\nSetup:\n"
	@printf "  make sync              Install app dependencies with uv\n"
	@printf "  make sync-test         Install app + test dependencies\n"
	@printf "  make init-db           Initialize SQLite DB ($(DB))\n"
	@printf "  make ollama            Pull recommended Ollama model\n"
	@printf "\nCollect:\n"
	@printf "  make collect           Collect latest news (DB=$(DB), LIMIT=$(LIMIT))\n"
	@printf "  make refresh           Clear DB and collect latest news\n"
	@printf "  make collect-query     Collect by keyword (QUERY=$(QUERY))\n"
	@printf "  make backfill          Translate existing untranslated items\n"
	@printf "  make retranslate      Retranslate existing items with current prompt\n"
	@printf "\nRun / verify:\n"
	@printf "  make serve             Run local web app at http://$(HOST):$(PORT)\n"
	@printf "  make search            Search stored items (QUERY=$(QUERY))\n"
	@printf "  make hermes            Verify Hermes SQLite view\n"
	@printf "  make quality           Run DB quality checks\n"
	@printf "  make test              Run pytest\n"
	@printf "  make clean             Remove Python cache files\n"

sync:
	uv sync

sync-test:
	uv sync --extra test

init-db:
	uv run python -m bioscience_news_crawler init-db --db $(DB)

ollama:
	ollama pull gemma4:e4b

collect:
	uv run python -m bioscience_news_crawler collect --db $(DB) --all --limit $(LIMIT)

refresh:
	uv run python -m bioscience_news_crawler collect --db $(DB) --all --limit $(LIMIT) --replace

collect-query:
	uv run python -m bioscience_news_crawler collect --db $(DB) --all --query $(QUERY) --limit $(LIMIT)

backfill:
	uv run python -m bioscience_news_crawler translate-backfill --db $(DB) --limit 100

retranslate:
	uv run python -m bioscience_news_crawler translate-backfill --db $(DB) --limit 100 --force

search:
	uv run python -m bioscience_news_crawler search --db $(DB) --q $(QUERY)

serve:
	uv run python -m bioscience_news_crawler serve --db $(DB) --host $(HOST) --port $(PORT)

hermes:
	uv run python -m bioscience_news_crawler verify-hermes --db $(DB)

test:
	uv run python -m pytest

quality:
	@uv run python -c "import sqlite3, sys; conn=sqlite3.connect('$(DB)'); checks={'total':'SELECT COUNT(*) FROM items','missing_ko_summary':'SELECT COUNT(*) FROM items WHERE summary_ko IS NULL OR length(summary_ko) < 40','content_omitted':\"SELECT COUNT(*) FROM items WHERE coalesce(summary_ko, '') LIKE '%생략%' OR coalesce(summary, '') LIKE '%omitted%'\",'old_items':\"SELECT COUNT(*) FROM items WHERE latest_at < datetime('now', '-90 days')\",'future_items':\"SELECT COUNT(*) FROM items WHERE latest_at > datetime('now', '+1 day')\",'short_original_summary':'SELECT COUNT(*) FROM items WHERE summary IS NULL OR length(summary) < 80','journal_only_pubmed':\"SELECT COUNT(*) FROM items WHERE source_family='pubmed' AND length(summary) < 80\"}; failed=False; [print(f'{k}: {v}') or (k!='total' and v!=0 and globals().__setitem__('failed', True)) for k, v in ((name, conn.execute(sql).fetchone()[0]) for name, sql in checks.items())]; conn.close(); sys.exit(1 if failed else 0)"

clean:
	find src tests -type d -name __pycache__ -prune -exec rm -rf {} +
