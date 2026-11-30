"""Boolean query matching, synonym expansion, exclusion rules, and scope filtering."""

from __future__ import annotations

import re
import unicodedata

from processing.models import Article, SearchConfig

_INVALID_ABSTRACTS = {
    "",
    "n/a",
    "na",
    "none",
    "null",
    "no abstract",
    "no abstract available",
    "abstract not available",
    "not available",
}


def normalize_text(text: str) -> str:
    """Lowercase and strip diacritics while preserving word characters."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.lower().split())


def compile_term_pattern(term: str) -> re.Pattern[str]:
    """Compile a case-insensitive whole-term/phrase regex pattern."""
    norm_term = normalize_text(term)
    escaped = re.escape(norm_term)
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


def count_term_occurrences(term: str, normalized_text: str) -> int:
    """Count non-overlapping occurrences of a term in normalized text."""
    if not term or not normalized_text:
        return 0
    pattern = compile_term_pattern(term)
    return len(pattern.findall(normalized_text))


def _split_inline_or(term: str) -> list[str]:
    """Allow 'termA|termB' syntax inside mandatory terms."""
    return [part.strip() for part in term.split("|") if part.strip()]


def extract_concept_groups(config: SearchConfig) -> list[list[str]]:
    """Return unified AND-ed concept groups, where each group is a list of OR-ed terms."""
    groups: list[list[str]] = []
    for b_group in config.boolean_groups:
        if b_group:
            groups.append(list(b_group))
    for term in config.mandatory_terms:
        options = _split_inline_or(term)
        if options:
            groups.append(options)
    for syn_group in config.synonym_groups:
        if syn_group:
            groups.append(list(syn_group))
    return groups


def has_valid_abstract(article: Article, min_length: int = 30) -> bool:
    """Return True if the article has a meaningful, non-placeholder abstract."""
    abs_clean = (article.abstract or "").strip()
    if len(abs_clean) < min_length:
        return False
    if abs_clean.lower() in _INVALID_ABSTRACTS:
        return False
    return True


def matches_scope(article: Article, config: SearchConfig) -> bool:
    """Check year range and abstract validity constraints."""
    if config.start_year is not None or config.end_year is not None:
        if article.year is None:
            return False
        if config.start_year is not None and article.year < config.start_year:
            return False
        if config.end_year is not None and article.year > config.end_year:
            return False

    if config.require_abstract and not has_valid_abstract(article, config.min_abstract_length):
        return False

    return True


def matches_boolean_rules(article: Article, config: SearchConfig) -> bool:
    """Evaluate NOT exclusions, AND mandatory terms, and OR synonym groups."""
    combined = normalize_text(f"{article.title} {article.abstract}")
    if not combined:
        return False

    # NOT: reject if any exclusion term appears
    for excl in config.exclude_terms:
        if count_term_occurrences(excl, combined) > 0:
            return False

    # AND / OR concept groups: every group must have at least one matching term
    groups = extract_concept_groups(config)
    for group in groups:
        if not any(count_term_occurrences(term, combined) > 0 for term in group):
            return False

    return True


def filter_articles(articles: list[Article], config: SearchConfig) -> list[Article]:
    """Filter articles by scope (years, valid abstract) and boolean precision rules."""
    return [
        article
        for article in articles
        if matches_scope(article, config) and matches_boolean_rules(article, config)
    ]
