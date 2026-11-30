"""CrossRef API connector for complementary search, DOI validation, and metadata enrichment."""

from __future__ import annotations

import logging
import re
from typing import Any, Optional
from urllib.parse import quote

from connectors.base import BaseConnector
from processing.models import Article, SearchConfig, normalize_doi

logger = logging.getLogger(__name__)

_JATS_TAG_RE = re.compile(r"<[^>]+>")


def _clean_crossref_abstract(raw_abstract: Optional[str]) -> str:
    """Strip JATS/XML tags often present in CrossRef abstracts."""
    if not raw_abstract:
        return ""
    text = _JATS_TAG_RE.sub(" ", raw_abstract)
    return " ".join(text.split())


def _extract_year(item: dict[str, Any]) -> Optional[int]:
    """Extract publication year from CrossRef date-parts fields."""
    for field in ("published-print", "published-online", "published", "issued", "created"):
        date_obj = item.get(field) or {}
        parts = date_obj.get("date-parts") or []
        if parts and isinstance(parts[0], list) and parts[0]:
            year = parts[0][0]
            if isinstance(year, int):
                return year
    return None


class CrossRefConnector(BaseConnector):
    """Connector for the CrossRef Works API (https://api.crossref.org/works)."""

    SOURCE_NAME = "CrossRef"
    BASE_URL = "https://api.crossref.org/works"

    def __init__(self, email: str = "researcher@example.com", **kwargs: Any) -> None:
        kwargs.setdefault("min_request_interval", 0.15)
        super().__init__(email=email, **kwargs)

    def _parse_item(self, item: dict[str, Any]) -> Optional[Article]:
        """Convert a CrossRef work item into an Article."""
        titles = item.get("title") or []
        title = (titles[0] if titles else "").strip()
        if not title:
            return None

        authors: list[str] = []
        for author in item.get("author") or []:
            given = (author.get("given") or "").strip()
            family = (author.get("family") or "").strip()
            full_name = f"{given} {family}".strip() or (author.get("name") or "").strip()
            if full_name:
                authors.append(full_name)

        containers = item.get("container-title") or []
        journal = (containers[0] if containers else "").strip()
        abstract = _clean_crossref_abstract(item.get("abstract"))

        pdf_url: Optional[str] = None
        for link in item.get("link") or []:
            if (link.get("content-type") or "").lower() == "application/pdf" and link.get("URL"):
                pdf_url = link["URL"]
                break

        return Article(
            title=title,
            authors=authors,
            year=_extract_year(item),
            journal=journal,
            abstract=abstract,
            doi=item.get("DOI"),
            citation_count=int(item.get("is-referenced-by-count") or 0),
            pdf_url=pdf_url,
            url=item.get("URL"),
            sources=[self.SOURCE_NAME],
        )

    def search(self, config: SearchConfig) -> list[Article]:
        """Search CrossRef works with cursor pagination and Polite Pool mailto."""
        query = config.build_api_query()
        if not query:
            logger.warning("[CrossRef] Empty search query; skipping.")
            return []

        filters = ["type:journal-article"]
        if config.start_year:
            filters.append(f"from-pub-date:{config.start_year}-01-01")
        if config.end_year:
            filters.append(f"until-pub-date:{config.end_year}-12-31")

        articles: list[Article] = []
        cursor: Optional[str] = "*"
        rows = min(100, max(1, config.limit))

        while cursor and len(articles) < config.limit:
            params = {
                "query": query,
                "filter": ",".join(filters),
                "rows": min(rows, config.limit - len(articles)),
                "cursor": cursor,
                "mailto": self.email,
            }
            data = self._request_json(self.BASE_URL, params=params)
            if not data:
                break

            message = data.get("message") or {}
            items = message.get("items") or []
            if not items:
                break

            for item in items:
                article = self._parse_item(item)
                if article:
                    articles.append(article)
                if len(articles) >= config.limit:
                    break

            next_cursor = message.get("next-cursor")
            if not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor

        logger.info("[CrossRef] Collected %d articles.", len(articles))
        return articles

    def fetch_by_doi(self, doi: str) -> Optional[Article]:
        """Validate a DOI and retrieve authoritative bibliographic metadata from CrossRef."""
        norm_doi = normalize_doi(doi)
        if not norm_doi:
            return None
        url = f"{self.BASE_URL}/{quote(norm_doi, safe='')}"
        data = self._request_json(url, params={"mailto": self.email})
        if not data:
            return None
        message = data.get("message")
        if not isinstance(message, dict):
            return None
        return self._parse_item(message)

    def validate_and_enrich(self, articles: list[Article], max_lookups: int = 30) -> list[Article]:
        """Enrich articles missing journal, authors, or year using CrossRef DOI lookup."""
        lookups = 0
        for article in articles:
            if lookups >= max_lookups:
                break
            if not article.doi:
                continue
            needs_enrichment = not article.journal or not article.authors or not article.year
            if not needs_enrichment:
                continue

            lookups += 1
            cr_article = self.fetch_by_doi(article.doi)
            if not cr_article:
                continue

            if not article.journal and cr_article.journal:
                article.journal = cr_article.journal
            if not article.authors and cr_article.authors:
                article.authors = cr_article.authors
            if not article.year and cr_article.year:
                article.year = cr_article.year
            if len(cr_article.abstract) > len(article.abstract):
                article.abstract = cr_article.abstract
            if not article.pdf_url and cr_article.pdf_url:
                article.pdf_url = cr_article.pdf_url
            article.citation_count = max(article.citation_count, cr_article.citation_count)
            if self.SOURCE_NAME not in article.sources:
                article.sources.append(self.SOURCE_NAME)

        return articles
