from __future__ import annotations

from bioscience_news_crawler.collectors.api import collect_clinicaltrials, collect_pubmed, fetch_pubmed_abstracts, is_recent_date
from bioscience_news_crawler.cli import enabled_rss_feeds
from bioscience_news_crawler.collectors.rss import _clean_markup_text, _keyword_url


def test_pubmed_latest_uses_default_bioscience_query(monkeypatch):
    captured = {}

    def fake_fetch_json(url: str):
        captured["url"] = url
        return {"esearchresult": {"idlist": []}}

    monkeypatch.setattr("bioscience_news_crawler.collectors.api._fetch_json", fake_fetch_json)

    assert collect_pubmed(None, 5) == []
    assert "term=cancer+OR+oncology+OR+clinical+trial" in captured["url"]
    assert "sort=pub+date" in captured["url"]


def test_clinicaltrials_latest_omits_query_term(monkeypatch):
    captured = {}

    def fake_fetch_json(url: str):
        captured["url"] = url
        return {"studies": []}

    monkeypatch.setattr("bioscience_news_crawler.collectors.api._fetch_json", fake_fetch_json)

    assert collect_clinicaltrials(None, 5) == []
    assert "query.term" not in captured["url"]
    assert "sort=LastUpdatePostDate%3Adesc" in captured["url"]


def test_pubmed_abstract_parser_extracts_readable_text(monkeypatch):
    class Response:
        body = b"""
        <PubmedArticleSet>
          <PubmedArticle>
            <MedlineCitation><PMID>123</PMID><Article><Abstract>
              <AbstractText>First <i>inline</i> sentence.</AbstractText>
              <AbstractText Label="Results">Second sentence.</AbstractText>
            </Abstract></Article></MedlineCitation>
          </PubmedArticle>
        </PubmedArticleSet>
        """

    monkeypatch.setattr("bioscience_news_crawler.collectors.api.fetch_bytes", lambda url: Response())

    assert fetch_pubmed_abstracts(["123"]) == {"123": "First inline sentence. Results: Second sentence."}


def test_recent_date_filter_rejects_old_records():
    assert not is_recent_date("2012-10-02")


def test_enabled_rss_feeds_contains_verified_professional_news():
    names = {name for _, name, _ in enabled_rss_feeds()}

    assert "NCI Cancer.gov News RSS" in names
    assert "ScienceDaily Health & Medicine RSS" in names
    assert "ScienceDaily Cancer RSS" in names
    assert "Fierce Biotech RSS" in names
    assert "Fierce Pharma RSS" in names
    assert "Endpoints News RSS" in names
    assert "STAT News RSS" in names


def test_rss_markup_title_is_cleaned():
    assert _clean_markup_text('<a href="/x">Compass Therapeutics</a>') == "Compass Therapeutics"


def test_rss_latest_uses_static_feed_url_without_keyword():
    assert _keyword_url("https://example.com/rss", None, "pubmed") == "https://example.com/rss"


def test_rss_keyword_adds_supported_query():
    assert _keyword_url("https://pubmed.ncbi.nlm.nih.gov/rss/search/", "biomarker", "pubmed").endswith("?term=biomarker")
