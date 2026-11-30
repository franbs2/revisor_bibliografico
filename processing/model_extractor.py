"""Heuristic extraction of ML tool / model names from scientific article titles."""

from __future__ import annotations

import re

_PREFIX_DELIM_RE = re.compile(r"^\s*([^:\-–—]{2,40}?)\s*(?::|(?:\s+[-–—]\s+))")

_GENERIC_PREFIX_WORDS = {
    "review",
    "survey",
    "study",
    "analysis",
    "evaluation",
    "comparison",
    "comparative",
    "prediction",
    "classification",
    "identification",
    "discovery",
    "design",
    "machine",
    "deep",
    "learning",
    "antimicrobial",
    "peptide",
    "peptides",
    "novel",
    "improved",
    "towards",
    "toward",
    "beyond",
    "correction",
    "erratum",
    "editorial",
    "commentary",
    "letter",
    "brief",
    "communication",
    "protocol",
    "benchmark",
    "benchmarking",
}

_STOP_TOKENS = {
    "AMP",
    "AMPs",
    "SVM",
    "SVMs",
    "CNN",
    "CNNs",
    "RNN",
    "RNNs",
    "LSTM",
    "BiLSTM",
    "GRU",
    "BERT",
    "GAT",
    "GNN",
    "GNNs",
    "NLP",
    "ML",
    "DL",
    "AI",
    "RF",
    "MLP",
    "AUC",
    "ROC",
    "MIC",
    "DNA",
    "RNA",
    "mRNA",
    "rRNA",
    "COVID-19",
    "SARS-CoV-2",
    "k-mer",
    "k-mers",
    "10-fold",
    "5-fold",
    "cross-validation",
    "2D",
    "3D",
    "1D",
}

_STOP_TOKENS_LOWER = {t.lower() for t in _STOP_TOKENS}

# e.g. sAMPpred-GAT, Deep-AmPEP30, iAMP-2L, AMP-BERT
_HYPHEN_TOOL_RE = re.compile(r"\b[a-zA-Z]*[A-Z][a-zA-Z0-9]*(?:-[a-zA-Z0-9]+)+\b")

# e.g. AMPlify, AMPScanner, PeptideBERT, HydrAMP, TransImbAMP, CalcAMP, PepGAN
_MIXED_CASE_RE = re.compile(
    r"\b(?:[a-z]+[A-Z][a-zA-Z0-9]*|[A-Z]{2,}[a-z]+[a-zA-Z0-9]*|[A-Z][a-z]+[A-Z][a-zA-Z0-9]*)\b"
)

# e.g. AI4AMP, APD3, AMP2L
_ALNUM_TOOL_RE = re.compile(r"\b[a-zA-Z]*[A-Z][a-zA-Z]*\d+[a-zA-Z0-9]*\b")


def _is_generic_prefix(prefix: str) -> bool:
    words = re.findall(r"[a-zA-Z]+", prefix.lower())
    if not words or len(prefix.split()) > 3:
        return True
    if any(w in _GENERIC_PREFIX_WORDS for w in words):
        return True
    return False


def _is_valid_tool_token(token: str) -> bool:
    if not token or len(token) < 3:
        return False
    if token.lower() in _STOP_TOKENS_LOWER:
        return False
    # Reject hyphenated all-lowercase words
    if "-" in token and token.islower():
        return False
    return True


def extract_model_name(title: str) -> str:
    """Heuristically extract a tool or model name (e.g. AMPlify, Macrel) from an article title."""
    cleaned_title = " ".join((title or "").split())
    if not cleaned_title:
        return ""

    # 1. Check title prefix before ':' or ' - '
    prefix_match = _PREFIX_DELIM_RE.match(cleaned_title)
    if prefix_match:
        candidate = prefix_match.group(1).strip()
        if not _is_generic_prefix(candidate) and candidate.lower() not in _STOP_TOKENS_LOWER:
            return candidate

    # 2. Scan for mixed-case, hyphenated, or alphanumeric tool names
    for pattern in (_HYPHEN_TOOL_RE, _MIXED_CASE_RE, _ALNUM_TOOL_RE):
        for match in pattern.finditer(cleaned_title):
            token = match.group(0)
            if _is_valid_tool_token(token):
                return token

    return ""
