from __future__ import annotations

from bioscience_news_crawler.cli import collect_items
from bioscience_news_crawler.collectors.fixtures import fixture_items
from bioscience_news_crawler.web import create_app


def test_korean_search_ui_preserves_original_titles(tmp_path):
    db_path = tmp_path / "web.db"
    collect_items(db_path, fixture_items(), "fixture", "pytest")
    app = create_app(db_path)

    response = app.test_client().get("/?q=oncology")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "바이오사이언스 뉴스 아카이브" in body
    assert "키워드" in body
    assert "표적 항암 임상시험 메타데이터가 문헌 모니터링을 개선" in body
    assert "ASCO 공식 RSS는 아직 검증되지 않아 보류" not in body
    assert "2026-04-25T02:00:00Z" not in body


def test_detail_page_shows_korean_body_and_original_source(tmp_path):
    db_path = tmp_path / "detail.db"
    collect_items(db_path, fixture_items(), "fixture", "pytest")
    app = create_app(db_path)
    client = app.test_client()

    listing = client.get("/?q=oncology").get_data(as_text=True)
    target = "표적 항암 임상시험 메타데이터가 문헌 모니터링을 개선"
    title_pos = listing.index(target)
    start = listing.rfind("/items/", 0, title_pos)
    item_url = listing[start : listing.index('"', start)]
    response = client.get(item_url)

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "원문 전체 번역" in body
    assert "제목 번역" in body
    assert "초록/본문 번역" in body
    assert "영어 원문" in body
    assert "원문 제목" in body
    assert "원문 초록/본문" in body
    assert "Targeted oncology trial metadata improves literature monitoring" in body
    assert "이 항목은 항암 임상시험 정보" not in body
