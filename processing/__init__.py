"""Processing package: models, filtering, scoring, deduplication, and snowballing."""

from processing.deduplication import deduplicate_articles, merge_articles
from processing.filtering import (
    filter_articles,
    has_valid_abstract,
    matches_boolean_rules,
    matches_scope,
)
from processing.model_extractor import extract_model_name
from processing.models import Article, SearchConfig, normalize_doi
from processing.scoring import score_and_sort_articles, score_article
from processing.snowballing import run_snowballing

__all__ = [
    "Article",
    "SearchConfig",
    "normalize_doi",
    "extract_model_name",
    "filter_articles",
    "has_valid_abstract",
    "matches_boolean_rules",
    "matches_scope",
    "score_article",
    "score_and_sort_articles",
    "deduplicate_articles",
    "merge_articles",
    "run_snowballing",
]
