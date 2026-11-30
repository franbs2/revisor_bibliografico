"""OpenAlex API connector with cursor pagination and inverted-index abstract reconstruction."""

from __future__ import annotations

import logging
from typing import Any, Optional

from connectors.base import BaseConnector
from processing.models import Article, SearchConfig

logger = logging.getLogger(__name__)


def reconstruct_abstract(inverted_index: Optional[dict[str, list[int]]]) -> str:
    """Reconstruct plain-text abstract from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positioned_words: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                positioned_words.append((pos, word))
    if not positioned_words:
        return ""
    positioned_words.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positioned_words)


def _extract_openalex_short_id(openalex_id: Optional[str]) -> Optional[str]:
    """Normalize an OpenAlex ID URL (https://openalex.org/W123) to its short ID (W123)."""
    if not openalex_id:
        return None
    return openalex_id.rstrip("/").split("/")[-1]


class OpenAlexConnector(BaseConnector):
    """Connector for the OpenAlex Works API (https://api.openalex.org/works)."""

    SOURCE_NAME = "OpenAlex"
    BASE_URL = "https://api.openalex.org/works"

    def __init__(self, email: str = "researcher@example.com", **kwargs: Any) -> None:
        kwargs.setdefault("min_request_interval", 0.12)
        super().__init__(email=email, **kwargs)

    def _parse_work(self, work: dict[str, Any]) -> Optional[Article]:
        """Convert an OpenAlex work JSON object into an Article."""
        title = (work.get("title") or work.get("display_name") or "").strip()
        if not title:
            return None

        authors: list[str] = []
        for authorship in work.get("authorships") or []:
            author_obj = authorship.get("author") or {}
            name = (author_obj.get("display_name") or "").strip()
            if name:
                authors.append(name)

        primary_loc = work.get("primary_location") or {}
        source_obj = primary_loc.get("source") or {}
        journal = (source_obj.get("display_name") or "").strip()

        best_oa = work.get("best_oa_location") or {}
        oa_info = work.get("open_access") or {}
        pdf_url = best_oa.get("pdf_url") or oa_info.get("oa_url") or primary_loc.get("pdf_url")

        abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
        openalex_id = _extract_openalex_short_id(work.get("id"))

        return Article(
            title=title,
            authors=authors,
            year=work.get("publication_year"),
            journal=journal,
            abstract=abstract,
            doi=work.get("doi"),
            citation_count=int(work.get("cited_by_count") or 0),
            influential_citation_count=0,
            pdf_url=pdf_url,
            url=work.get("id"),
            sources=[self.SOURCE_NAME],
            openalex_id=openalex_id,
            referenced_works=list(work.get("referenced_works") or []),
            cited_by_api_url=work.get("cited_by_api_url"),
        )

    def search(self, config: SearchConfig) -> list[Article]:
        """Search OpenAlex works using title_and_abstract.search and cursor pagination."""
        query = config.build_api_query()
        if not query:
            logger.warning("[OpenAlex] Empty search query; skipping.")
            return []

        filters = [f"title_and_abstract.search:{query}", "type:article"]
        if config.start_year:
            filters.append(f"from_publication_date:{config.start_year}-01-01")
        if config.end_year:
            filters.append(f"to_publication_date:{config.end_year}-12-31")

        filter_str = ",".join(filters)
        articles: list[Article] = []
        cursor: Optional[str] = "*"
        per_page = min(200, max(1, config.limit))

        while cursor and len(articles) < config.limit:
            params = {
                "filter": filter_str,
                "per-page": min(per_page, config.limit - len(articles)),
                "cursor": cursor,
                "mailto": self.email,
            }
            data = self._request_json(self.BASE_URL, params=params)
            if not data:
                break

            results = data.get("results") or []
            if not results:
                break

            for work in results:
                article = self._parse_work(work)
                if article:
                    articles.append(article)
                if len(articles) >= config.limit:
                    break

            cursor = (data.get("meta") or {}).get("next_cursor")

        logger.info("[OpenAlex] Collected %d articles.", len(articles))
        return articles

    def fetch_works_by_ids(self, openalex_ids: list[str]) -> list[Article]:
        """Fetch multiple OpenAlex works in batches using openalex_id OR filter."""
        short_ids = [
            sid for sid in (_extract_openalex_short_id(oid) for oid in openalex_ids) if sid
        ]
        if not short_ids:
            return []

        articles: list[Article] = []
        batch_size = 50
        for i in range(0, len(short_ids), batch_size):
            batch = short_ids[i : i + batch_size]
            params = {
                "filter": f"openalex_id:{'|'.join(batch)}",
                "per-page": len(batch),
                "mailto": self.email,
            }
            data = self._request_json(self.BASE_URL, params=params)
            if not data:
                continue
            for work in data.get("results") or []:
                article = self._parse_work(work)
                if article:
                    articles.append(article)
        return articles

    def fetch_citing_works(self, cited_by_api_url: str, limit: int = 50) -> list[Article]:
        """Fetch works citing a given OpenAlex work via its cited_by_api_url."""
        if not cited_by_api_url:
            return []

        articles: list[Article] = []
        cursor: Optional[str] = "*"
        per_page = min(200, max(1, limit))

        while cursor and len(articles) < limit:
            params = {
                "per-page": min(per_page, limit - len(articles)),
                "cursor": cursor,
                "mailto": self.email,
            }
            data = self._request_json(cited_by_api_url, params=params)
            if not data:
                break
            results = data.get("results") or []
            if not results:
                break
            for work in results:
                article = self._parse_work(work)
                if article:
                    articles.append(article)
                if len(articles) >= limit:
                    break
            cursor = (data.get("meta") or {}).get("next_cursor")

        return articles

    def resolve_work(
        self,
        doi: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Optional[Article]:
        """Resolve an article (e.g. from Semantic Scholar) to an OpenAlex work for snowballing."""
        if doi:
            url = f"{self.BASE_URL}/https://doi.org/{doi}"
            data = self._request_json(url, params={"mailto": self.email})
            if data and data.get("id"):
                return self._parse_work(data)

        if title:
            params = {
                "search": title,
                "per-page": 1,
                "mailto": self.email,
            }
            data = self._request_json(self.BASE_URL, params=params)
            results = (data or {}).get("results") or []
            if results:
                return self._parse_work(results[0])

        return None
