"""Core data models for the bibliometric review and retrieval system."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    """Normalize a DOI string to lowercase canonical form without URL prefix."""
    if not doi:
        return None
    cleaned = doi.strip()
    prefixes = (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
    )
    lowered = cleaned.lower()
    for prefix in prefixes:
        if lowered.startswith(prefix):
            cleaned = cleaned[len(prefix):]
            break
    cleaned = cleaned.strip().lower()
    return cleaned if cleaned else None


@dataclass
class Article:
    """Represents a scientific article normalized across bibliographic databases."""

    title: str
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    journal: str = ""
    abstract: str = ""
    doi: Optional[str] = None
    citation_count: int = 0
    influential_citation_count: int = 0
    pdf_url: Optional[str] = None
    url: Optional[str] = None
    sources: list[str] = field(default_factory=list)
    search_origin: str = "Busca Direta"
    relevance_score: float = 0.0
    openalex_id: Optional[str] = None
    referenced_works: list[str] = field(default_factory=list)
    cited_by_api_url: Optional[str] = None
    possible_model_name: str = ""
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.title = " ".join((self.title or "").split())
        self.abstract = " ".join((self.abstract or "").split())
        self.journal = " ".join((self.journal or "").split())
        self.doi = normalize_doi(self.doi)
        if not self.url and self.doi:
            self.url = f"https://doi.org/{self.doi}"
        if not self.possible_model_name and self.title:
            from processing.model_extractor import extract_model_name

            self.possible_model_name = extract_model_name(self.title)
        # Deduplicate sources while preserving insertion order
        seen: set[str] = set()
        unique_sources: list[str] = []
        for src in self.sources:
            if src and src not in seen:
                seen.add(src)
                unique_sources.append(src)
        self.sources = unique_sources

    @property
    def authors_formatted(self) -> str:
        """Return authors joined by semicolon for tabular display."""
        return "; ".join(self.authors) if self.authors else "Desconhecido"

    @property
    def sources_formatted(self) -> str:
        """Return sources joined by comma."""
        return ", ".join(self.sources) if self.sources else ""


@dataclass
class SearchConfig:
    """Configuration for multi-source search, boolean filtering, scoring, and snowballing."""

    mandatory_terms: list[str] = field(default_factory=list)
    synonym_groups: list[list[str]] = field(default_factory=list)
    boolean_groups: list[list[str]] = field(default_factory=list)
    exclude_terms: list[str] = field(default_factory=list)
    start_year: Optional[int] = 2016
    end_year: Optional[int] = None
    limit: int = 100
    enable_snowballing: bool = False
    snowball_top_n: int = 15
    snowball_per_seed_limit: int = 50
    email: str = "researcher@example.com"
    validate_crossref: bool = True
    require_abstract: bool = True
    min_abstract_length: int = 30
    title_similarity_threshold: float = 0.90

    def __post_init__(self) -> None:
        self.mandatory_terms = [t.strip() for t in self.mandatory_terms if t and t.strip()]
        self.synonym_groups = [
            [s.strip() for s in group if s and s.strip()]
            for group in self.synonym_groups
            if any(s and s.strip() for s in group)
        ]
        self.boolean_groups = [
            [s.strip() for s in group if s and s.strip()]
            for group in self.boolean_groups
            if any(s and s.strip() for s in group)
        ]
        self.exclude_terms = [t.strip() for t in self.exclude_terms if t and t.strip()]
        if self.end_year is None:
            self.end_year = datetime.now().year

    @staticmethod
    def _format_term(term: str) -> str:
        return f'"{term}"' if " " in term else term

    def build_api_query(self) -> str:
        """Build a boolean query string: (group1) AND (group2) AND (group3)."""
        clauses: list[str] = []

        for group in self.boolean_groups:
            if len(group) == 1:
                clauses.append(f"({self._format_term(group[0])})")
            elif len(group) > 1:
                joined = " OR ".join(self._format_term(t) for t in group)
                clauses.append(f"({joined})")

        for term in self.mandatory_terms:
            if "|" in term:
                subterms = [self._format_term(p.strip()) for p in term.split("|") if p.strip()]
                if subterms:
                    clauses.append(f"({' OR '.join(subterms)})")
            else:
                clauses.append(self._format_term(term))

        for group in self.synonym_groups:
            if len(group) == 1:
                clauses.append(self._format_term(group[0]))
            elif len(group) > 1:
                joined = " OR ".join(self._format_term(t) for t in group[:6])
                clauses.append(f"({joined})")

        return " AND ".join(clauses).strip()

    def all_positive_terms(self) -> list[str]:
        """Return a flat, deduplicated list of all positive terms."""
        seen: set[str] = set()
        terms: list[str] = []
        for group in self.boolean_groups:
            for term in group:
                low = term.lower()
                if low not in seen:
                    seen.add(low)
                    terms.append(term)
        for term in self.mandatory_terms:
            low = term.lower()
            if low not in seen:
                seen.add(low)
                terms.append(term)
        for group in self.synonym_groups:
            for term in group:
                low = term.lower()
                if low not in seen:
                    seen.add(low)
                    terms.append(term)
        return terms
