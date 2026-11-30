"""Semantic Scholar Graph API connector with offset pagination and rate-limit control."""

from __future__ import annotations

import logging
from typing import Any, Optional

from connectors.base import BaseConnector
from processing.models import Article, SearchConfig

logger = logging.getLogger(__name__)


class SemanticScholarConnector(BaseConnector):
    """Connector for the Semantic Scholar Academic Graph API."""

    SOURCE_NAME = "Semantic Scholar"
    BASE_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
    FIELDS = (
        "title,authors,year,abstract,citationCount,"
        "influentialCitationCount,externalIds,openAccessPdf,venue,url"
    )

    def __init__(self, email: str = "researcher@example.com", **kwargs: Any) -> None:
        kwargs.setdefault("min_request_interval", 1.1)
        kwargs.setdefault("base_backoff", 2.0)
        super().__init__(email=email, **kwargs)

    @staticmethod
    def _build_s2_query(config: SearchConfig) -> str:
        """Build a boolean or keyword query compatible with Semantic Scholar search."""
        if config.boolean_groups:
            return config.build_api_query()
        terms: list[str] = []
        for term in config.mandatory_terms:
            terms.append(f'"{term}"' if " " in term else term)
        for group in config.synonym_groups:
            if group:
                primary = group[0]
                terms.append(f'"{primary}"' if " " in primary else primary)
        return " ".join(terms).strip()

    def _parse_paper(self, paper: dict[str, Any]) -> Optional[Article]:
        """Convert a Semantic Scholar paper JSON object into an Article."""
        title = (paper.get("title") or "").strip()
        if not title:
            return None

        authors = [
            (a.get("name") or "").strip()
            for a in (paper.get("authors") or [])
            if (a.get("name") or "").strip()
        ]
        external_ids = paper.get("externalIds") or {}
        doi = external_ids.get("DOI")
        oa_pdf = paper.get("openAccessPdf") or {}
        pdf_url = oa_pdf.get("url")

        year_val = paper.get("year")
        year = int(year_val) if isinstance(year_val, int) else None

        return Article(
            title=title,
            authors=authors,
            year=year,
            journal=(paper.get("venue") or "").strip(),
            abstract=(paper.get("abstract") or "").strip(),
            doi=doi,
            citation_count=int(paper.get("citationCount") or 0),
            influential_citation_count=int(paper.get("influentialCitationCount") or 0),
            pdf_url=pdf_url,
            url=paper.get("url"),
            sources=[self.SOURCE_NAME],
        )

    def search(self, config: SearchConfig) -> list[Article]:
        """Search Semantic Scholar papers using offset pagination."""
        query = self._build_s2_query(config)
        if not query:
            logger.warning("[Semantic Scholar] Empty search query; skipping.")
            return []

        year_filter: Optional[str] = None
        if config.start_year and config.end_year:
            year_filter = f"{config.start_year}-{config.end_year}"
        elif config.start_year:
            year_filter = f"{config.start_year}-"
        elif config.end_year:
            year_filter = f"-{config.end_year}"

        articles: list[Article] = []
        offset = 0
        page_size = min(100, max(1, config.limit))

        while len(articles) < config.limit:
            batch_limit = min(page_size, config.limit - len(articles))
            params: dict[str, Any] = {
                "query": query,
                "offset": offset,
                "limit": batch_limit,
                "fields": self.FIELDS,
            }
            if year_filter:
                params["year"] = year_filter

            data = self._request_json(self.BASE_URL, params=params)
            if not data:
                break

            papers = data.get("data") or []
            if not papers:
                break

            for paper in papers:
                article = self._parse_paper(paper)
                if article:
                    articles.append(article)
                if len(articles) >= config.limit:
                    break

            next_offset = data.get("next")
            if next_offset is None or len(papers) < batch_limit:
                break
            offset = int(next_offset)

        logger.info("[Semantic Scholar] Collected %d articles.", len(articles))
        return articles
