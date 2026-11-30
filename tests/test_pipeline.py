"""Comprehensive unit and integration tests for the bibliometric review system."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from connectors.crossref import CrossRefConnector
from connectors.europe_pmc import EuropePMCConnector
from connectors.openalex import OpenAlexConnector, reconstruct_abstract
from connectors.semantic_scholar import SemanticScholarConnector
from exporters.bibtex_exporter import escape_bibtex, export_to_bibtex
from processing.deduplication import deduplicate_articles
from processing.filtering import filter_articles
from processing.model_extractor import extract_model_name
from processing.models import Article, SearchConfig, normalize_doi
from processing.scoring import score_and_sort_articles, score_article
from processing.snowballing import run_snowballing


class TestModelsAndConnectors(unittest.TestCase):
    def test_normalize_doi(self) -> None:
        self.assertEqual(normalize_doi("https://doi.org/10.1000/XYZ"), "10.1000/xyz")
        self.assertEqual(normalize_doi("DOI:10.1000/ABC "), "10.1000/abc")
        self.assertIsNone(normalize_doi(""))

    def test_reconstruct_abstract(self) -> None:
        inv = {
            "Machine": [0],
            "learning": [1, 4],
            "improves": [2],
            "triage": [3],
            "accuracy.": [5],
        }
        self.assertEqual(
            reconstruct_abstract(inv),
            "Machine learning improves triage learning accuracy.",
        )
        self.assertEqual(reconstruct_abstract(None), "")

    def test_openalex_pagination_and_retry(self) -> None:
        session = MagicMock()
        resp_429 = MagicMock(status_code=429, headers={"Retry-After": "0.01"})
        resp_page1 = MagicMock(
            status_code=200,
            json=lambda: {
                "meta": {"next_cursor": "cursor2"},
                "results": [
                    {
                        "id": "https://openalex.org/W1",
                        "title": "Machine Learning in Triage",
                        "publication_year": 2023,
                        "cited_by_count": 20,
                        "doi": "https://doi.org/10.1000/oa1",
                        "abstract_inverted_index": {
                            "Machine": [0],
                            "learning": [1],
                            "improves": [2],
                            "emergency": [3],
                            "triage": [4],
                            "significantly.": [5],
                        },
                        "authorships": [{"author": {"display_name": "Ana Silva"}}],
                        "primary_location": {"source": {"display_name": "Journal A"}},
                        "open_access": {"oa_url": "https://example.org/oa1.pdf"},
                    }
                ],
            },
        )
        resp_page2 = MagicMock(
            status_code=200,
            json=lambda: {
                "meta": {"next_cursor": None},
                "results": [
                    {
                        "id": "https://openalex.org/W2",
                        "title": "Deep Learning Triage Models",
                        "publication_year": 2024,
                        "cited_by_count": 5,
                        "doi": "https://doi.org/10.1000/oa2",
                        "abstract_inverted_index": {
                            "Deep": [0],
                            "learning": [1],
                            "for": [2],
                            "clinical": [3],
                            "triage": [4],
                            "validation.": [5],
                        },
                        "authorships": [{"author": {"display_name": "Carlos Souza"}}],
                    }
                ],
            },
        )
        session.get.side_effect = [resp_429, resp_page1, resp_page2]

        conn = OpenAlexConnector(
            email="test@example.org",
            min_request_interval=0.0,
            base_backoff=0.01,
            session=session,
        )
        cfg = SearchConfig(mandatory_terms=["machine learning", "triage"], limit=5)
        articles = conn.search(cfg)

        self.assertEqual(len(articles), 2)
        self.assertEqual(articles[0].openalex_id, "W1")
        self.assertEqual(articles[0].pdf_url, "https://example.org/oa1.pdf")
        self.assertIn("OpenAlex", articles[0].sources)

    def test_semantic_scholar_and_crossref_parsing(self) -> None:
        s2_session = MagicMock()
        s2_session.get.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "next": None,
                "data": [
                    {
                        "title": "Clinical Triage with Machine Learning",
                        "authors": [{"name": "Jane Doe"}],
                        "year": 2022,
                        "abstract": "We evaluate machine learning models for emergency triage.",
                        "citationCount": 42,
                        "influentialCitationCount": 7,
                        "externalIds": {"DOI": "10.1000/s2-1"},
                        "openAccessPdf": {"url": "https://example.org/s2.pdf"},
                        "venue": "JAMIA",
                    }
                ],
            },
        )
        s2 = SemanticScholarConnector(min_request_interval=0.0, session=s2_session)
        s2_arts = s2.search(SearchConfig(mandatory_terms=["triage"], limit=10))
        self.assertEqual(len(s2_arts), 1)
        self.assertEqual(s2_arts[0].influential_citation_count, 7)

        cr_session = MagicMock()
        cr_session.get.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "message": {
                    "items": [
                        {
                            "title": ["CrossRef Triage Study"],
                            "author": [{"given": "John", "family": "Smith"}],
                            "published-print": {"date-parts": [[2021, 5, 1]]},
                            "container-title": ["BMJ Open"],
                            "abstract": "<jats:p>Machine learning triage study in hospitals.</jats:p>",
                            "DOI": "10.1000/cr-1",
                            "is-referenced-by-count": 11,
                        }
                    ],
                    "next-cursor": None,
                }
            },
        )
        cr = CrossRefConnector(min_request_interval=0.0, session=cr_session)
        cr_arts = cr.search(SearchConfig(mandatory_terms=["triage"], limit=10))
        self.assertEqual(len(cr_arts), 1)
        self.assertEqual(cr_arts[0].abstract, "Machine learning triage study in hospitals.")
        self.assertEqual(cr_arts[0].year, 2021)

    def test_europe_pmc_pagination_and_parsing(self) -> None:
        epmc_session = MagicMock()
        page1 = MagicMock(
            status_code=200,
            json=lambda: {
                "nextCursorMark": "cursor2",
                "resultList": {
                    "result": [
                        {
                            "title": "<i>AMPlify</i>: attentive deep learning model for AMPs",
                            "pubYear": "2022",
                            "journalTitle": "BMC Genomics",
                            "abstractText": "<p>AMPlify predicts antimicrobial peptides using attention.</p>",
                            "doi": "10.1186/s12864-022-0001",
                            "citedByCount": 48,
                            "pmcid": "PMC900001",
                            "isOpenAccess": "Y",
                            "authorList": {"author": [{"fullName": "Chenyue Li"}]},
                        }
                    ]
                },
            },
        )
        page2 = MagicMock(
            status_code=200,
            json=lambda: {
                "nextCursorMark": "cursor2",
                "resultList": {"result": []},
            },
        )
        epmc_session.get.side_effect = [page1, page2]
        epmc = EuropePMCConnector(min_request_interval=0.0, session=epmc_session)
        cfg = SearchConfig(
            boolean_groups=[
                ["antimicrobial peptide", "AMPs"],
                ["deep learning"],
                ["predicts"],
            ],
            start_year=2016,
            limit=10,
        )
        arts = epmc.search(cfg)
        self.assertEqual(len(arts), 1)
        self.assertEqual(arts[0].possible_model_name, "AMPlify")
        self.assertEqual(arts[0].pdf_url, "https://europepmc.org/articles/PMC900001?pdf=render")
        self.assertIn("Europe PMC", arts[0].sources)


class TestPrecisionPipeline(unittest.TestCase):
    def test_boolean_and_scope_filtering(self) -> None:
        cfg = SearchConfig(
            mandatory_terms=["machine learning"],
            synonym_groups=[["emergency department", "triage"]],
            exclude_terms=["narrative review"],
            start_year=2020,
            end_year=2025,
        )
        valid = Article(
            title="Machine learning for triage",
            abstract="This study applies machine learning in the emergency department setting.",
            year=2023,
        )
        excluded = Article(
            title="Machine learning for triage: a narrative review",
            abstract="A comprehensive narrative review of machine learning in triage.",
            year=2023,
        )
        old = Article(
            title="Machine learning for triage",
            abstract="This study applies machine learning in triage settings.",
            year=2015,
        )
        no_abs = Article(title="Machine learning for triage", abstract="N/A", year=2023)

        kept = filter_articles([valid, excluded, old, no_abs], cfg)
        self.assertEqual([a.title for a in kept], [valid.title])

    def test_boolean_groups_query_and_precision_filter(self) -> None:
        cfg = SearchConfig(
            boolean_groups=[
                ["antimicrobial peptide", "AMPs"],
                ["machine learning", "deep learning"],
                ["prediction", "classifier"],
            ],
        )
        self.assertEqual(cfg.start_year, 2016)
        self.assertEqual(cfg.snowball_top_n, 15)
        self.assertEqual(
            cfg.build_api_query(),
            '("antimicrobial peptide" OR AMPs) AND ("machine learning" OR "deep learning") AND (prediction OR classifier)',
        )

        match_all = Article(
            title="Macrel: antimicrobial peptide screening",
            abstract="We build a machine learning classifier for AMPs prediction.",
            year=2020,
        )
        missing_group3 = Article(
            title="Antimicrobial peptide synthesis",
            abstract="We use deep learning to synthesize novel AMPs in the lab.",
            year=2021,
        )
        kept = filter_articles([match_all, missing_group3], cfg)
        self.assertEqual([a.title for a in kept], [match_all.title])

    def test_model_name_extraction_heuristic(self) -> None:
        cases = [
            ("AMPlify: attentive deep learning model for discovery of novel AMPs", "AMPlify"),
            ("Macrel: antimicrobial peptide screening in genomes", "Macrel"),
            ("AMPScanner vr.2: deep neural network for AMP prediction", "AMPScanner vr.2"),
            ("sAMPpred-GAT: prediction of antimicrobial peptides by graph attention", "sAMPpred-GAT"),
            ("PeptideBERT: A Language Model Based on Transformers", "PeptideBERT"),
            ("Deep-AmPEP30: Improve Short Antimicrobial Peptides Prediction", "Deep-AmPEP30"),
            ("Prediction of antimicrobial peptides using HydrAMP", "HydrAMP"),
            ("Machine learning for antimicrobial peptide prediction: a comparative study", ""),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(extract_model_name(title), expected)

    def test_scoring_weights_and_ordering(self) -> None:
        cfg = SearchConfig(
            mandatory_terms=["machine learning", "triage"],
            start_year=2020,
            end_year=2026,
        )
        high_title = Article(
            title="Machine learning for emergency triage",
            abstract="We evaluate machine learning models for triage accuracy.",
            year=2024,
            citation_count=30,
            influential_citation_count=5,
        )
        low_title = Article(
            title="Hospital workflow optimization",
            abstract="This paper discusses machine learning and triage briefly.",
            year=2024,
            citation_count=1,
        )
        s_high = score_article(high_title, cfg, current_year=2026)
        s_low = score_article(low_title, cfg, current_year=2026)
        self.assertGreater(s_high, s_low)
        self.assertGreaterEqual(s_high, 0.0)
        self.assertLessEqual(s_high, 100.0)

        ranked = score_and_sort_articles([low_title, high_title], cfg, current_year=2026)
        self.assertEqual(ranked[0].title, high_title.title)

    def test_deduplication_doi_and_fuzzy_title_merge(self) -> None:
        a1 = Article(
            title="Machine Learning in Emergency Triage",
            abstract="Short abstract.",
            doi="https://doi.org/10.1000/DUP",
            citation_count=10,
            sources=["OpenAlex"],
        )
        a2 = Article(
            title="Machine Learning in Emergency Triage",
            abstract="A much longer and more complete abstract describing the methodology.",
            doi="10.1000/dup",
            citation_count=15,
            influential_citation_count=3,
            pdf_url="https://example.org/full.pdf",
            sources=["Semantic Scholar"],
        )
        a3 = Article(
            title="Machine Learning in Emergency Triage!",
            abstract="Duplicate without DOI from CrossRef.",
            doi=None,
            citation_count=12,
            journal="Journal of Medical AI",
            sources=["CrossRef"],
        )

        deduped = deduplicate_articles([a1, a2, a3], title_similarity_threshold=0.90)
        self.assertEqual(len(deduped), 1)
        merged = deduped[0]
        self.assertEqual(merged.citation_count, 15)
        self.assertEqual(merged.influential_citation_count, 3)
        self.assertEqual(merged.pdf_url, "https://example.org/full.pdf")
        self.assertEqual(merged.journal, "Journal of Medical AI")
        self.assertEqual(merged.sources, ["OpenAlex", "Semantic Scholar", "CrossRef"])

    def test_snowballing_pipeline(self) -> None:
        cfg = SearchConfig(
            mandatory_terms=["machine learning", "triage"],
            start_year=2016,
            end_year=2026,
            enable_snowballing=True,
            snowball_top_n=15,
        )
        seed = Article(
            title="Machine learning for triage",
            abstract="Machine learning triage validation study in hospitals.",
            year=2022,
            doi="10.1000/seed",
            openalex_id="W100",
            referenced_works=["https://openalex.org/W50", "https://openalex.org/W49"],
            cited_by_api_url="https://api.openalex.org/works?filter=cites:W100",
            relevance_score=90.0,
            sources=["OpenAlex"],
        )
        backward_art = Article(
            title="Foundational machine learning triage",
            abstract="Early machine learning model for clinical triage.",
            year=2019,
            doi="10.1000/back",
            sources=["OpenAlex"],
        )
        too_old_backward = Article(
            title="Legacy machine learning triage",
            abstract="Old machine learning model for clinical triage from 2012.",
            year=2012,
            doi="10.1000/old",
            sources=["OpenAlex"],
        )
        forward_art = Article(
            title="Recent machine learning triage benchmark",
            abstract="New benchmark of machine learning in triage.",
            year=2025,
            doi="10.1000/fwd",
            sources=["OpenAlex"],
        )

        oa_mock = MagicMock(spec=OpenAlexConnector)
        oa_mock.fetch_works_by_ids.return_value = [backward_art, too_old_backward]
        oa_mock.fetch_citing_works.return_value = [forward_art]

        result = run_snowballing([seed], oa_mock, cfg)
        self.assertEqual(len(result), 3)
        origins = {a.doi: a.search_origin for a in result}
        self.assertNotIn("10.1000/old", origins)
        self.assertEqual(origins["10.1000/back"], "Snowballing (Backward)")
        self.assertEqual(origins["10.1000/fwd"], "Snowballing (Forward)")


class TestExporters(unittest.TestCase):
    def test_bibtex_export_and_escaping(self) -> None:
        self.assertEqual(escape_bibtex("AI & ML: 100%"), r"AI \& ML: 100\%")
        articles = [
            Article(
                title="Machine Learning & Triage",
                authors=["Ana Silva", "João Souza"],
                year=2023,
                journal="Journal_of_AI",
                abstract="100% accuracy in triage.",
                doi="10.1000/bib1",
                pdf_url="https://example.org/bib1.pdf",
                citation_count=25,
                relevance_score=88.5,
                sources=["OpenAlex", "Semantic Scholar"],
            )
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            bib_path = export_to_bibtex(articles, Path(tmpdir) / "out.bib")
            content = bib_path.read_text(encoding="utf-8")
            self.assertIn("@article{silva2023machine,", content)
            self.assertIn(r"Machine Learning \& Triage", content)
            self.assertIn("doi = {10.1000/bib1}", content)

    def test_excel_export_if_openpyxl_available(self) -> None:
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            self.skipTest("openpyxl not installed in current test environment")

        from exporters.excel_exporter import EXCEL_COLUMNS, export_to_excel

        articles = [
            Article(
                title="Machine Learning Triage",
                authors=["Ana Silva"],
                year=2023,
                journal="JAMIA",
                abstract="Detailed abstract about machine learning in triage.",
                doi="10.1000/xlsx1",
                pdf_url="https://example.org/xlsx1.pdf",
                citation_count=12,
                relevance_score=84.2,
                sources=["OpenAlex"],
            )
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx_path = export_to_excel(articles, Path(tmpdir) / "out.xlsx")
            wb = openpyxl.load_workbook(xlsx_path)
            ws = wb.active
            headers = [ws.cell(row=1, column=i).value for i in range(1, len(EXCEL_COLUMNS) + 1)]
            self.assertEqual(headers, [c[0] for c in EXCEL_COLUMNS])
            self.assertEqual(ws.cell(row=2, column=2).value, "Machine Learning Triage")


if __name__ == "__main__":
    unittest.main()
