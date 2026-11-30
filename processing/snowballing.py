"""Automated Backward and Forward Snowballing module using OpenAlex citation graphs."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from processing.deduplication import deduplicate_articles
from processing.filtering import filter_articles
from processing.models import Article, SearchConfig
from processing.scoring import score_and_sort_articles

if TYPE_CHECKING:
    from connectors.openalex import OpenAlexConnector

logger = logging.getLogger(__name__)


def run_snowballing(
    ranked_articles: list[Article],
    openalex: OpenAlexConnector,
    config: SearchConfig,
) -> list[Article]:
    """Perform Backward & Forward Snowballing on the Top-N highest-scoring articles."""
    if not ranked_articles:
        return []

    seeds = ranked_articles[: config.snowball_top_n]
    logger.info("[Snowballing] Expanding citation graph from Top %d seed articles...", len(seeds))

    snowballed_raw: list[Article] = []

    for seed in seeds:
        working_seed = seed
        if not working_seed.openalex_id or (
            not working_seed.referenced_works and not working_seed.cited_by_api_url
        ):
            resolved = openalex.resolve_work(doi=working_seed.doi, title=working_seed.title)
            if resolved:
                working_seed = resolved

        # Backward Snowballing (referenced_works)
        if working_seed.referenced_works:
            ref_ids = working_seed.referenced_works[: config.snowball_per_seed_limit]
            backward_works = openalex.fetch_works_by_ids(ref_ids)
            for art in backward_works:
                art.search_origin = "Snowballing (Backward)"
                snowballed_raw.append(art)

        # Forward Snowballing (cited_by_api_url)
        if working_seed.cited_by_api_url:
            forward_works = openalex.fetch_citing_works(
                working_seed.cited_by_api_url,
                limit=config.snowball_per_seed_limit,
            )
            for art in forward_works:
                art.search_origin = "Snowballing (Forward)"
                snowballed_raw.append(art)

    logger.info("[Snowballing] Retrieved %d raw candidate articles.", len(snowballed_raw))

    filtered_snowball = filter_articles(snowballed_raw, config)
    logger.info(
        "[Snowballing] %d candidate articles passed precision & scope filters.",
        len(filtered_snowball),
    )

    combined = list(ranked_articles) + filtered_snowball
    deduped = deduplicate_articles(
        combined,
        title_similarity_threshold=config.title_similarity_threshold,
    )
    return score_and_sort_articles(deduped, config)
