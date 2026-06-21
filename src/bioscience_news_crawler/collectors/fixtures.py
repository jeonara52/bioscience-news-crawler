from __future__ import annotations


def fixture_items() -> list[dict[str, object]]:
    items = [
        {
            "source_family": "pubmed",
            "source_name": "PubMed E-utilities",
            "external_key": "pubmed-39000001",
            "title": "Targeted oncology trial metadata improves literature monitoring",
            "summary": "This PubMed-style abstract explains how oncology trial metadata and biomarker evidence can improve literature monitoring workflows for researchers who need readable article context.",
            "published_at": "2026-04-24",
            "updated_at": "2026-04-25T02:00:00Z",
            "canonical_url": "https://pubmed.ncbi.nlm.nih.gov/39000001/",
            "pmid": "39000001",
        },
        {
            "source_family": "clinicaltrials",
            "source_name": "ClinicalTrials.gov API v2",
            "external_key": "NCT09990001",
            "title": "A Phase 2 Study of AR-MUSK in Advanced Solid Tumors",
            "summary": "This ClinicalTrials.gov record describes a Phase 2 study in advanced solid tumors, including protocol context that can be summarized for a Korean news-style clinical research feed.",
            "published_at": "2026-04-20",
            "updated_at": "2026-04-25",
            "canonical_url": "https://clinicaltrials.gov/study/NCT09990001",
            "nct_id": "NCT09990001",
        },
        {
            "source_family": "professional_news",
            "source_name": "NCI Cancer.gov News RSS",
            "external_key": "nci-news-1",
            "title": "NCI reports advances in cancer screening research",
            "summary": "This professional oncology news fixture reports advances in cancer screening research and provides enough context for a readable Korean news summary in the local web app.",
            "published_at": "2026-04-26T00:30:00Z",
            "canonical_url": "https://www.cancer.gov/news-events/cancer-currents-blog/fixture-screening",
        },
    ]
    korean_text = {
        "pubmed-39000001": {
            "title_ko": "표적 항암 임상시험 메타데이터가 문헌 모니터링을 개선",
            "summary_ko": "종양학 모니터링과 바이오마커 근거에 관한 PubMed 형식의 초록입니다.",
        },
        "NCT09990001": {
            "title_ko": "진행성 고형암 대상 AR-MUSK 2상 연구",
            "summary_ko": "ClinicalTrials.gov 프로토콜 요약입니다.",
        },
        "nci-news-1": {
            "title_ko": "NCI, 암 검진 연구 진전 소식 공개",
            "summary_ko": "전문 종양학 공개 RSS 대체 출처 예시 항목입니다.",
        },
    }
    for item in items:
        item.update(korean_text.get(str(item["external_key"]), {}))
    return items
