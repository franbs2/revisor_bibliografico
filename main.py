"""CLI entry point and orchestration pipeline for automated bibliometric screening."""

from __future__ import annotations

import argparse
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.table import Table

from connectors import (
    CrossRefConnector,
    EuropePMCConnector,
    OpenAlexConnector,
    SemanticScholarConnector,
)
from exporters import export_to_bibtex, export_to_excel
from processing import (
    Article,
    SearchConfig,
    deduplicate_articles,
    filter_articles,
    run_snowballing,
    score_and_sort_articles,
)

console = Console()


def _parse_csv_list(raw: Optional[str]) -> list[str]:
    """Parse a comma-separated string into a clean list of non-empty items."""
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="revisor_bibliografico",
        description=(
            "Sistema de Busca e Triagem Bibliográfica Automatizada "
            "(OpenAlex + Semantic Scholar + CrossRef + Snowballing)"
        ),
    )
    parser.add_argument(
        "--group1",
        type=str,
        default="",
        help="Grupo Booleano 1 (termos OR separados por vírgula, combinado com AND com outros grupos).",
    )
    parser.add_argument(
        "--group2",
        type=str,
        default="",
        help="Grupo Booleano 2 (termos OR separados por vírgula, combinado com AND com outros grupos).",
    )
    parser.add_argument(
        "--group3",
        type=str,
        default="",
        help="Grupo Booleano 3 (termos OR separados por vírgula, combinado com AND com outros grupos).",
    )
    parser.add_argument(
        "-t",
        "--terms",
        type=str,
        default="",
        help="Termos obrigatórios (AND) separados por vírgula. Suporta OR interno com '|'.",
    )
    parser.add_argument(
        "-s",
        "--synonyms",
        action="append",
        default=[],
        help=(
            "Grupo de sinônimos (OR) separados por vírgula. "
            "Pode ser repetido para múltiplos conceitos (ex: -s 'LLM,GPT' -s 'saude,clinica')."
        ),
    )
    parser.add_argument(
        "-e",
        "--exclude",
        type=str,
        default="",
        help="Termos de exclusão (NOT) separados por vírgula (ex: 'narrative review,case report').",
    )
    parser.add_argument(
        "-y",
        "--start-year",
        type=int,
        default=2016,
        help="Ano inicial de publicação (padrão: 2016).",
    )
    parser.add_argument(
        "--end-year",
        type=int,
        default=datetime.now().year,
        help="Ano final de publicação (padrão: ano atual).",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=100,
        help="Limite máximo de artigos coletados por fonte (padrão: 100).",
    )
    parser.add_argument(
        "--snowballing",
        action="store_true",
        help="Ativa Backward & Forward Snowballing via OpenAlex nos Top 15 artigos.",
    )
    parser.add_argument(
        "--no-crossref-enrich",
        action="store_true",
        help="Desativa validação/enriquecimento complementar de DOIs na CrossRef.",
    )
    parser.add_argument(
        "--email",
        type=str,
        default="researcher@example.com",
        help="E-mail para cabeçalho User-Agent (Polite Pool das APIs).",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=str,
        default="output",
        help="Diretório de saída para .xlsx e .bib (padrão: output).",
    )
    parser.add_argument(
        "-p",
        "--prefix",
        type=str,
        default="triagem_bibliografica",
        help="Prefixo dos arquivos gerados (padrão: triagem_bibliografica).",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Inicia o menu interativo no terminal.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Exibe logs detalhados das requisições.",
    )
    return parser


def interactive_config() -> tuple[SearchConfig, Path, str]:
    """Prompt the user interactively for search parameters."""
    console.print("\n[bold cyan]=== Revisor Bibliográfico Automatizado ===[/bold cyan]")
    terms_raw = console.input(
        "[bold]Termos obrigatórios (AND, separados por vírgula): [/bold]"
    ).strip()
    syn_raw = console.input(
        "[bold]Grupos de sinônimos (OR, grupos separados por ';' e termos por ','): [/bold]"
    ).strip()
    excl_raw = console.input(
        "[bold]Termos de exclusão (NOT, separados por vírgula, opcional): [/bold]"
    ).strip()
    start_year_raw = console.input("[bold]Ano inicial (padrão 2016): [/bold]").strip()
    limit_raw = console.input("[bold]Limite por fonte (padrão 100): [/bold]").strip()
    snowball_raw = console.input("[bold]Ativar Snowballing nos Top 15? (s/N): [/bold]").strip()
    email_raw = console.input(
        "[bold]E-mail para Polite Pool (padrão researcher@example.com): [/bold]"
    ).strip()
    prefix_raw = console.input(
        "[bold]Prefixo dos arquivos de saída (padrão triagem_bibliografica): [/bold]"
    ).strip()

    synonym_groups = [
        _parse_csv_list(group) for group in syn_raw.split(";") if group.strip()
    ]
    start_year = int(start_year_raw) if start_year_raw.isdigit() else 2016
    limit = int(limit_raw) if limit_raw.isdigit() and int(limit_raw) > 0 else 100
    enable_snowballing = snowball_raw.lower() in {"s", "sim", "y", "yes"}
    email = email_raw or "researcher@example.com"
    prefix = prefix_raw or "triagem_bibliografica"

    config = SearchConfig(
        mandatory_terms=_parse_csv_list(terms_raw),
        synonym_groups=synonym_groups,
        exclude_terms=_parse_csv_list(excl_raw),
        start_year=start_year,
        limit=limit,
        enable_snowballing=enable_snowballing,
        email=email,
    )
    return config, Path("output"), prefix


def _print_summary(articles: list[Article], excel_path: Path, bib_path: Path) -> None:
    """Display a formatted summary table of the Top 10 articles in the console."""
    console.print(
        f"\n[bold green]Triagem concluída![/bold green] "
        f"Total de artigos relevantes: [bold]{len(articles)}[/bold]"
    )
    console.print(f"  • Planilha Excel: [underline]{excel_path}[/underline]")
    console.print(f"  • Arquivo BibTeX: [underline]{bib_path}[/underline]\n")

    if not articles:
        return

    table = Table(title="Top 10 Artigos por Score de Relevância", show_lines=True)
    table.add_column("Score", justify="right", style="bold cyan", width=7)
    table.add_column("Ano", justify="center", width=6)
    table.add_column("Citações", justify="right", width=9)
    table.add_column("Modelo", style="yellow", max_width=18)
    table.add_column("Título", style="white", max_width=46)
    table.add_column("Fontes", style="magenta", max_width=22)
    table.add_column("Origem", style="green", max_width=20)

    for art in articles[:10]:
        table.add_row(
            f"{art.relevance_score:.2f}",
            str(art.year or "N/A"),
            str(art.citation_count),
            art.possible_model_name or "-",
            art.title[:90] + ("..." if len(art.title) > 90 else ""),
            art.sources_formatted,
            art.search_origin,
        )
    console.print(table)


def run_pipeline(
    config: SearchConfig,
    output_dir: Path = Path("output"),
    prefix: str = "triagem_bibliografica",
) -> dict[str, object]:
    """Execute the full multi-source retrieval, filtering, scoring, snowballing, and export pipeline."""
    openalex = OpenAlexConnector(email=config.email)
    s2 = SemanticScholarConnector(email=config.email)
    crossref = CrossRefConnector(email=config.email)
    europe_pmc = EuropePMCConnector(email=config.email)

    connectors = [openalex, s2, crossref, europe_pmc]
    raw_articles: list[Article] = []

    console.print(
        f"[cyan]Iniciando coleta multi-fonte[/cyan] "
        f"(Query: [bold]{config.build_api_query()}[/bold])..."
    )

    with ThreadPoolExecutor(max_workers=4) as executor:
        future_map = {executor.submit(conn.search, config): conn.SOURCE_NAME for conn in connectors}
        for future in as_completed(future_map):
            source_name = future_map[future]
            try:
                results = future.result()
                console.print(f"  • {source_name}: [bold]{len(results)}[/bold] artigos coletados.")
                raw_articles.extend(results)
            except Exception as exc:  # pragma: no cover - defensive guard
                logging.getLogger(__name__).error("[%s] Erro na coleta: %s", source_name, exc)

    deduped = deduplicate_articles(
        raw_articles,
        title_similarity_threshold=config.title_similarity_threshold,
    )
    console.print(
        f"[cyan]Deduplicação inicial:[/cyan] {len(raw_articles)} brutos -> "
        f"[bold]{len(deduped)}[/bold] únicos."
    )

    if config.validate_crossref and deduped:
        console.print("[cyan]Validando/enriquecendo metadados faltantes via CrossRef...[/cyan]")
        deduped = crossref.validate_and_enrich(deduped)

    filtered = filter_articles(deduped, config)
    console.print(
        f"[cyan]Motor de Precisão (Boolean + Escopo + Abstract):[/cyan] "
        f"[bold]{len(filtered)}[/bold] artigos aprovados."
    )

    ranked = score_and_sort_articles(filtered, config)

    if config.enable_snowballing and ranked:
        console.print(
            f"[cyan]Executando Snowballing (Backward + Forward) nos Top {config.snowball_top_n}...[/cyan]"
        )
        ranked = run_snowballing(ranked, openalex, config)
        console.print(
            f"[cyan]Pós-Snowballing:[/cyan] [bold]{len(ranked)}[/bold] artigos ranqueados."
        )

    excel_path = export_to_excel(ranked, output_dir / f"{prefix}.xlsx")
    bib_path = export_to_bibtex(ranked, output_dir / f"{prefix}.bib")
    _print_summary(ranked, excel_path, bib_path)

    return {
        "articles": ranked,
        "excel_path": excel_path,
        "bib_path": bib_path,
        "raw_count": len(raw_articles),
        "deduped_count": len(deduped),
    }


def main(argv: Optional[list[str]] = None) -> int:
    """CLI main entry point."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    boolean_groups = [
        _parse_csv_list(g)
        for g in (args.group1, args.group2, args.group3)
        if _parse_csv_list(g)
    ]

    if args.interactive or (not args.terms and not args.synonyms and not boolean_groups):
        config, output_dir, prefix = interactive_config()
    else:
        synonym_groups = [_parse_csv_list(s) for s in args.synonyms if _parse_csv_list(s)]
        config = SearchConfig(
            mandatory_terms=_parse_csv_list(args.terms),
            synonym_groups=synonym_groups,
            boolean_groups=boolean_groups,
            exclude_terms=_parse_csv_list(args.exclude),
            start_year=args.start_year,
            end_year=args.end_year,
            limit=args.limit,
            enable_snowballing=args.snowballing,
            validate_crossref=not args.no_crossref_enrich,
            email=args.email,
        )
        output_dir = Path(args.output_dir)
        prefix = args.prefix

    if not config.mandatory_terms and not config.synonym_groups and not config.boolean_groups:
        console.print("[bold red]Erro:[/bold red] Informe ao menos um termo de busca ou grupo.")
        return 1

    run_pipeline(config, output_dir=output_dir, prefix=prefix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
