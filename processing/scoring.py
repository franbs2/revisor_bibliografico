"""Relevance scoring algorithm (0-100) combining Title (50%), Abstract (30%), and Impact (20%)."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Optional

from processing.filtering import (
    count_term_occurrences,
    extract_concept_groups,
    normalize_text,
)
from processing.models import Article, SearchConfig


def _group_coverage_and_hits(groups: list[list[str]], normalized_text: str) -> tuple[float, int]:
    """Compute fraction of concept groups matched and total unique-term hit count."""
    if not groups or not normalized_text:
        return 0.0, 0

    matched_groups = 0
    total_hits = 0
    seen_terms: set[str] = set()

    for group in groups:
        group_matched = False
        for term in group:
            low = term.lower()
            hits = count_term_occurrences(term, normalized_text)
            if hits > 0:
                group_matched = True
                if low not in seen_terms:
                    total_hits += hits
                    seen_terms.add(low)
        if group_matched:
            matched_groups += 1

    coverage = matched_groups / len(groups)
    return coverage, total_hits


def score_article(
    article: Article,
    config: SearchConfig,
    current_year: Optional[int] = None,
) -> float:
    """Calculate a 0-100 relevance score: Title (50%) + Abstract (30%) + Impact (20%)."""
    ref_year = current_year or datetime.now().year
    groups = extract_concept_groups(config)

    norm_title = normalize_text(article.title)
    norm_abstract = normalize_text(article.abstract)

    # 1. Title relevance (weight 50%)
    if groups:
        title_cov, title_hits = _group_coverage_and_hits(groups, norm_title)
        title_density = 1.0 - math.exp(-0.7 * title_hits)
        title_score = 50.0 * (0.75 * title_cov + 0.25 * title_density)
    else:
        title_score = 0.0

    # 2. Abstract relevance (weight 30%)
    if groups:
        abs_cov, abs_hits = _group_coverage_and_hits(groups, norm_abstract)
        abs_density = 1.0 - math.exp(-0.35 * abs_hits)
        abstract_score = 30.0 * (0.65 * abs_cov + 0.35 * abs_density)
    else:
        abstract_score = 0.0

    # 3. Normalized citation impact (weight 20%)
    age_years = max(1, ref_year - article.year + 1) if article.year else 5
    citations_per_year = max(0, article.citation_count) / age_years
    cpy_norm = min(1.0, math.log1p(citations_per_year) / math.log1p(50.0))

    if article.influential_citation_count > 0:
        inf_norm = min(1.0, math.log1p(article.influential_citation_count) / math.log1p(15.0))
        impact_norm = 0.70 * cpy_norm + 0.30 * inf_norm
    else:
        impact_norm = cpy_norm

    impact_score = 20.0 * impact_norm

    total = min(100.0, max(0.0, title_score + abstract_score + impact_score))
    return round(total, 2)


def score_and_sort_articles(
    articles: list[Article],
    config: SearchConfig,
    current_year: Optional[int] = None,
) -> list[Article]:
    """Score all articles and return them sorted descending by relevance_score and citations."""
    for article in articles:
        article.relevance_score = score_article(article, config, current_year=current_year)
    return sorted(
        articles,
        key=lambda a: (a.relevance_score, a.citation_count),
        reverse=True,
    )
