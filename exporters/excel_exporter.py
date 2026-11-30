"""Formatted Excel (.xlsx) exporter for bibliometric screening results."""

from __future__ import annotations

from pathlib import Path

from processing.models import Article

EXCEL_COLUMNS = [
    ("Score_Relevancia", 16),
    ("Titulo", 48),
    ("Possivel_Nome_Modelo", 24),
    ("Autores", 34),
    ("Ano", 10),
    ("Periodico", 28),
    ("Citacoes", 12),
    ("DOI", 26),
    ("Link_PDF", 34),
    ("Resumo", 64),
    ("Fontes", 24),
    ("Origem_Busca", 24),
]


def export_to_excel(articles: list[Article], output_path: str | Path) -> Path:
    """Export ranked articles to a formatted Excel (.xlsx) workbook."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise ImportError(
            "O pacote 'openpyxl' é necessário para exportar planilhas Excel. "
            "Instale com: pip install -r requirements.txt"
        ) from exc

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Artigos_Triagem"

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1A1A1A")
    link_font = Font(name="Calibri", size=10, color="0563C1", underline="single")
    zebra_fill = PatternFill(start_color="F5F8FC", end_color="F5F8FC", fill_type="solid")
    thin_side = Side(style="thin", color="D9E1F2")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Header row
    for col_idx, (col_name, col_width) in enumerate(EXCEL_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width

    ws.row_dimensions[1].height = 28

    # Data rows
    for row_idx, article in enumerate(articles, start=2):
        row_values = [
            round(article.relevance_score, 2),
            article.title,
            article.possible_model_name,
            article.authors_formatted,
            article.year,
            article.journal or "N/A",
            article.citation_count,
            article.doi or "",
            article.pdf_url or "",
            article.abstract,
            article.sources_formatted,
            article.search_origin,
        ]

        is_zebra = row_idx % 2 == 1
        for col_idx, value in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = body_font
            cell.border = cell_border
            if is_zebra:
                cell.fill = zebra_fill

            if col_idx == 1:
                cell.number_format = "0.00"
                cell.alignment = Alignment(horizontal="center", vertical="top")
            elif col_idx in (5, 7):
                cell.number_format = "0" if col_idx == 5 else "#,##0"
                cell.alignment = Alignment(horizontal="center", vertical="top")
            elif col_idx == 8 and article.doi:
                cell.hyperlink = f"https://doi.org/{article.doi}"
                cell.font = link_font
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            elif col_idx == 9 and article.pdf_url:
                cell.hyperlink = article.pdf_url
                cell.font = link_font
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

        ws.row_dimensions[row_idx].height = 54

    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(EXCEL_COLUMNS))
    ws.auto_filter.ref = f"A1:{last_col_letter}{max(1, len(articles) + 1)}"

    wb.save(path)
    return path
