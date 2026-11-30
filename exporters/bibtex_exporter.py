"""BibTeX (.bib) exporter compatible with Zotero, Mendeley, and Overleaf."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from processing.models import Article

_STOPWORDS = {"a", "an", "the", "of", "in", "on", "for", "and", "or", "to", "with", "using"}


def _ascii_slug(text: str) -> str:
    """Convert text to lowercase ASCII alphanumeric characters only."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_str = decomposed.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-zA-Z0-9]", "", ascii_str).lower()


def escape_bibtex(text: str) -> str:
    """Escape special LaTeX/BibTeX characters in metadata text."""
    if not text:
        return ""
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
    ]
    result = text
    for old, new in replacements:
        result = result.replace(old, new)
    return " ".join(result.split())


def _generate_citekey(article: Article, used_keys: set[str]) -> str:
    """Generate a unique, readable BibTeX citation key (e.g. silva2023machine)."""
    if article.authors:
        first_author = article.authors[0].strip()
        # Handle "Last, First" or "First Last"
        if "," in first_author:
            surname = first_author.split(",")[0].strip()
        else:
            surname = first_author.split()[-1].strip()
        author_slug = _ascii_slug(surname) or "unknown"
    else:
        author_slug = "unknown"

    year_str = str(article.year) if article.year else "nd"

    title_words = [_ascii_slug(w) for w in (article.title or "").split()]
    title_slug = next((w for w in title_words if w and w not in _STOPWORDS), "article")

    base_key = f"{author_slug}{year_str}{title_slug}"
    candidate = base_key
    suffix_idx = 0
    while candidate in used_keys:
        suffix = chr(ord("a") + (suffix_idx % 26))
        extra = "" if suffix_idx < 26 else str(suffix_idx // 26)
        candidate = f"{base_key}{suffix}{extra}"
        suffix_idx += 1

    used_keys.add(candidate)
    return candidate


def export_to_bibtex(articles: list[Article], output_path: str | Path) -> Path:
    """Export ranked articles to a UTF-8 BibTeX (.bib) file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    used_keys: set[str] = set()
    entries: list[str] = []

    for article in articles:
        citekey = _generate_citekey(article, used_keys)
        authors_bib = " and ".join(escape_bibtex(a) for a in article.authors) or "Unknown"

        fields: list[tuple[str, str]] = [
            ("title", f"{{{escape_bibtex(article.title)}}}"),
            ("author", escape_bibtex(authors_bib) if not article.authors else authors_bib),
        ]
        if article.year:
            fields.append(("year", str(article.year)))
        if article.journal:
            fields.append(("journal", escape_bibtex(article.journal)))
        if article.doi:
            fields.append(("doi", article.doi))
        if article.pdf_url:
            fields.append(("url", article.pdf_url))
        elif article.url:
            fields.append(("url", article.url))
        if article.abstract:
            fields.append(("abstract", escape_bibtex(article.abstract)))

        note_parts = [
            f"Score: {article.relevance_score:.2f}",
            f"Citations: {article.citation_count}",
            f"Origin: {article.search_origin}",
        ]
        if article.sources:
            note_parts.append(f"Sources: {', '.join(article.sources)}")
        fields.append(("note", escape_bibtex(" | ".join(note_parts))))

        lines = [f"@article{{{citekey},"]
        for idx, (k, v) in enumerate(fields):
            comma = "," if idx < len(fields) - 1 else ""
            lines.append(f"  {k} = {{{v}}}{comma}")
        lines.append("}")
        entries.append("\n".join(lines))

    content = "\n\n".join(entries) + ("\n" if entries else "")
    path.write_text(content, encoding="utf-8")
    return path
