"""Article deduplication by normalized DOI and title similarity, with smart metadata merge."""

from __future__ import annotations

import difflib
import re

from processing.models import Article

_NON_ALNUM_RE = re.compile(r"[^\w\s]")


def normalize_title_for_matching(title: str) -> str:
    """Normalize a title for fuzzy SequenceMatcher comparison."""
    cleaned = _NON_ALNUM_RE.sub(" ", (title or "").lower())
    return " ".join(cleaned.split())


def merge_articles(primary: Article, secondary: Article) -> Article:
    """Merge metadata from secondary into primary, preserving the richest fields."""
    if len(secondary.abstract) > len(primary.abstract):
        primary.abstract = secondary.abstract

    primary.citation_count = max(primary.citation_count, secondary.citation_count)
    primary.influential_citation_count = max(
        primary.influential_citation_count,
        secondary.influential_citation_count,
    )

    if not primary.pdf_url and secondary.pdf_url:
        primary.pdf_url = secondary.pdf_url
    if not primary.doi and secondary.doi:
        primary.doi = secondary.doi
        if not primary.url:
            primary.url = f"https://doi.org/{secondary.doi}"
    if not primary.url and secondary.url:
        primary.url = secondary.url
    if len(secondary.journal) > len(primary.journal):
        primary.journal = secondary.journal
    if len(secondary.authors) > len(primary.authors):
        primary.authors = list(secondary.authors)
    if primary.year is None and secondary.year is not None:
        primary.year = secondary.year

    if not primary.openalex_id and secondary.openalex_id:
        primary.openalex_id = secondary.openalex_id
    if not primary.referenced_works and secondary.referenced_works:
        primary.referenced_works = list(secondary.referenced_works)
    if not primary.cited_by_api_url and secondary.cited_by_api_url:
        primary.cited_by_api_url = secondary.cited_by_api_url

    for src in secondary.sources:
        if src not in primary.sources:
            primary.sources.append(src)

    # Prefer direct search label when found in both direct search and snowballing
    if primary.search_origin != "Busca Direta" and secondary.search_origin == "Busca Direta":
        primary.search_origin = "Busca Direta"

    return primary


def deduplicate_articles(
    articles: list[Article],
    title_similarity_threshold: float = 0.90,
) -> list[Article]:
    """Deduplicate articles using normalized DOI (primary) and title similarity (secondary)."""
    unique_articles: list[Article] = []
    doi_index: dict[str, int] = {}
    normalized_titles: list[str] = []

    for article in articles:
        norm_title = normalize_title_for_matching(article.title)

        # 1. Primary key: normalized DOI
        if article.doi and article.doi in doi_index:
            idx = doi_index[article.doi]
            merge_articles(unique_articles[idx], article)
            continue

        # 2. Secondary key: fuzzy title similarity (>= 0.90) when DOI is absent on either side
        matched_idx: int | None = None
        if norm_title:
            for idx, existing_norm_title in enumerate(normalized_titles):
                existing = unique_articles[idx]
                if article.doi and existing.doi and article.doi != existing.doi:
                    continue
                ratio = difflib.SequenceMatcher(None, norm_title, existing_norm_title).ratio()
                if ratio >= title_similarity_threshold:
                    matched_idx = idx
                    break

        if matched_idx is not None:
            merged = merge_articles(unique_articles[matched_idx], article)
            if merged.doi and merged.doi not in doi_index:
                doi_index[merged.doi] = matched_idx
            continue

        # 3. New unique article
        new_idx = len(unique_articles)
        unique_articles.append(article)
        normalized_titles.append(norm_title)
        if article.doi:
            doi_index[article.doi] = new_idx

    return unique_articles
