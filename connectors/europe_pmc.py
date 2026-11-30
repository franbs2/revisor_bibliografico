"""Europe PMC REST API connector with resultType=core and cursorMark pagination."""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

from connectors.base import BaseConnector
from processing.models import Article, SearchConfig

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_tags(text: Optional[str]) -> str:
    """Remove HTML/JATS tags from Europe PMC title/abstract strings."""
    if not text:
        return ""
    return " ".join(_TAG_RE.sub(" ", text).split())


class EuropePMCConnector(BaseConnector):
    """Connector for the Europe PMC Search API (resultType=core, format=json)."""

    SOURCE_NAME = "Europe PMC"
    BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

    def __init__(self, email: str = "researcher@example.com", **kwargs: Any) -> None:
        kwargs.setdefault("min_request_interval", 0.1)
        super().__init__(email=email, **kwargs)

    def _parse_result(self, item: dict[str, Any]) -> Optional[Article]:
        """Convert a Europe PMC result JSON object into an Article."""
        title = _strip_tags(item.get("title"))
        if not title:
            return None

        authors: list[str] = []
        author_list = (item.get("authorList") or {}).get("author") or []
        for author in author_list:
            name = (author.get("fullName") or "").strip()
            if not name:
                first = (author.get("firstName") or "").strip()
                last = (author.get("lastName") or "").strip()
                name = f"{first} {last}".strip()
            if name:
                authors.append(name)

        if not authors and item.get("authorString"):
            authors = [a.strip() for a in str(item["authorString"]).split(",") if a.strip()]

        pub_year_raw = item.get("pubYear")
        year: Optional[int] = None
        if pub_year_raw is not None:
            try:
                year = int(str(pub_year_raw).strip())
            except ValueError:
                year = None

        journal_info = (item.get("journalInfo") or {}).get("journal") or {}
        journal = (journal_info.get("title") or item.get("journalTitle") or "").strip()

        abstract = _strip_tags(item.get("abstractText"))
        doi = item.get("doi")

        pdf_url: Optional[str] = None
        ft_urls = (item.get("fullTextUrlList") or {}).get("fullTextUrl") or []
        for ft in ft_urls:
            if (ft.get("documentStyle") or "").lower() == "pdf" and ft.get("url"):
                pdf_url = ft["url"]
                break

        pmcid = item.get("pmcid")
        if not pdf_url and pmcid and (item.get("isOpenAccess") == "Y"):
            pdf_url = f"https://europepmc.org/articles/{pmcid}?pdf=render"

        url: Optional[str] = None
        if doi:
            url = f"https://doi.org/{doi}"
        elif item.get("pmid"):
            url = f"https://europepmc.org/article/MED/{item['pmid']}"
        elif pmcid:
            url = f"https://europepmc.org/article/PMC/{pmcid}"

        return Article(
            title=title,
            authors=authors,
            year=year,
            journal=journal,
            abstract=abstract,
            doi=doi,
            citation_count=int(item.get("citedByCount") or 0),
            pdf_url=pdf_url,
            url=url,
            sources=[self.SOURCE_NAME],
        )

    def search(self, config: SearchConfig) -> list[Article]:
        """Search Europe PMC using boolean query, resultType=core, and cursorMark."""
        base_query = config.build_api_query()
        if not base_query:
            logger.warning("[Europe PMC] Empty search query; skipping.")
            return []

        query = base_query
        if config.start_year is not None or config.end_year is not None:
            start_y = config.start_year if config.start_year is not None else 1900
            end_y = config.end_year if config.end_year is not None else 2100
            query = f"({base_query}) AND (PUB_YEAR:[{start_y} TO {end_y}])"

        articles: list[Article] = []
        cursor_mark: Optional[str] = "*"
        page_size = min(250, max(1, config.limit))

        while cursor_mark and len(articles) < config.limit:
            params = {
                "query": query,
                "resultType": "core",
                "format": "json",
                "pageSize": min(page_size, config.limit - len(articles)),
                "cursorMark": cursor_mark,
            }
            data = self._request_json(self.BASE_URL, params=params)
            if not data:
                break

            results = (data.get("resultList") or {}).get("result") or []
            if not results:
                break

            for item in results:
                article = self._parse_result(item)
                if article:
                    articles.append(article)
                if len(articles) >= config.limit:
                    break

            next_cursor = data.get("nextCursorMark")
            if not next_cursor or next_cursor == cursor_mark:
                break
            cursor_mark = next_cursor

        logger.info("[Europe PMC] Collected %d articles.", len(articles))
        return articles
