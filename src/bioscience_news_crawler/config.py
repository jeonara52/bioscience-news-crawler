from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


DEFAULT_DB_PATH = Path("data/news.db")
DEFAULT_USER_AGENT = "bioscience-news-crawler/0.1 (local archive; mailto:operator@example.com)"
REQUEST_TIMEOUT_SECONDS = 20


@dataclass(frozen=True)
class Source:
    family: str
    name: str
    url: str
    kind: str
    enabled: bool = True
    skip_reason: str | None = None


SOURCES: tuple[Source, ...] = (
    Source("collection", "Bioscience News Collection", "local:collection", "internal"),
    Source("pubmed", "PubMed E-utilities", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", "api"),
    Source("clinicaltrials", "ClinicalTrials.gov API v2", "https://clinicaltrials.gov/api/v2/studies", "api"),
    Source("professional_news", "NCI Cancer.gov News RSS", "https://www.cancer.gov/publishedcontent/rss/news-events/cancer-currents-blog.rss", "rss"),
    Source("professional_news", "ScienceDaily Health & Medicine RSS", "https://www.sciencedaily.com/rss/health_medicine.xml", "rss"),
    Source("professional_news", "ScienceDaily Cancer RSS", "https://www.sciencedaily.com/rss/health_medicine/cancer.xml", "rss"),
    Source("professional_news", "Fierce Biotech RSS", "https://www.fiercebiotech.com/rss/xml", "rss"),
    Source("professional_news", "Fierce Pharma RSS", "https://www.fiercepharma.com/rss/xml", "rss"),
    Source("professional_news", "Endpoints News RSS", "https://endpts.com/feed/", "rss"),
    Source("professional_news", "STAT News RSS", "https://www.statnews.com/feed/", "rss"),
)
