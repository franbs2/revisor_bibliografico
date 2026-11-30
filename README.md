# Revisor Bibliográfico Automatizado

Sistema modular em Python para busca, triagem, ranqueamento por relevância, deduplicação inteligente e *snowballing* automatizado de artigos científicos utilizando APIs abertas (**OpenAlex**, **Semantic Scholar** e **CrossRef**), sem necessidade de chaves de API obrigatórias.

## Funcionalidades

- **Coleta Multi-Fonte com Polite Pool (`mailto:`):**
  - **OpenAlex API:** Filtros avançados (`title_and_abstract.search`, `from_publication_date`, `type:article`), paginação por `cursor` e reconstrução automática de resumos a partir de `abstract_inverted_index`.
  - **Semantic Scholar API:** Metadados completos (`citationCount`, `influentialCitationCount`, `openAccessPdf`, `externalIds`) com paginação via `offset` e controle de *rate limit*.
  - **CrossRef API:** Busca complementar e validação/enriquecimento de DOIs, periódicos e metadados faltantes.
  - **Europe PMC API:** Busca em bioinformática/ciências da vida via `resultType=core`, `format=json` e paginação por `cursorMark`.
  - **Resiliência:** *Retry* automático com *backoff* exponencial (respeitando `Retry-After`) para códigos HTTP `429` e `5xx`.

- **Motor de Assertividade e Scoring (0–100):**
  - Grupos booleanos reais (`--group1`, `--group2`, `--group3`) combinados como `(grupo1) AND (grupo2) AND (grupo3)`, além de termos obrigatórios (`AND`), sinônimos (`OR`) e lista de exclusão (`NOT`).
  - Filtro de escopo temporal (`ano_inicio`, padrão `2016`, até `ano_fim`) e validação de resumo (*abstract* não vazio/placeholder).
  - Extração heurística de nome de ferramenta/modelo (`Possivel_Nome_Modelo`, ex: `AMPlify`, `Macrel`, `sAMPpred-GAT`, `PeptideBERT`, `Deep-AmPEP30`).
  - Pontuação de relevância ponderada: **Título (50%) + Resumo (30%) + Impacto Normalizado (20%)**.

- **Deduplicação e Merge Inteligente:**
  - Chave primária por **DOI normalizado** e chave secundária por **similaridade de título** (`difflib.SequenceMatcher >= 0.90`).
  - Preserva o resumo mais completo, maior contagem de citações, link direto do PDF Open Access e todas as bases onde o artigo foi encontrado.

- **Snowballing Automatizado (Opcional):**
  - Seleciona os **Top 15** artigos por Score de Relevância/Citações e consulta `referenced_works` (*Backward Snowballing*) e `cited_by_api_url` (*Forward Snowballing*) via OpenAlex, respeitando o recorte temporal (`>= start_year`), filtragem e deduplicação.

- **Exportação Estruturada:**
  - **Excel (`.xlsx`)** formatado com colunas `Score_Relevancia`, `Titulo`, `Possivel_Nome_Modelo`, `Autores`, `Ano`, `Periodico`, `Citacoes`, `DOI`, `Link_PDF`, `Resumo`, `Fontes`, `Origem_Busca`.
  - **BibTeX (`.bib`)** pronto para importação direta no Zotero, Mendeley ou Overleaf.

## Estrutura do Projeto

```text
revisor_bibliografico/
├── main.py                        # CLI (argparse + modo interativo) e orquestração
├── requirements.txt               # Dependências do projeto
├── README.md
├── connectors/
│   ├── __init__.py
│   ├── base.py                    # BaseConnector (Polite Pool, rate limit, exponential backoff)
│   ├── openalex.py                # OpenAlex API + reconstrução de abstract + snowballing helpers
│   ├── semantic_scholar.py        # Semantic Scholar Graph API
│   └── crossref.py                # CrossRef API + validação/enriquecimento de DOI
├── processing/
│   ├── __init__.py
│   ├── models.py                  # Dataclasses Article e SearchConfig
│   ├── filtering.py               # Busca booleana (AND/OR/NOT) e filtro de escopo
│   ├── scoring.py                 # Algoritmo de scoring 0-100
│   ├── deduplication.py           # Deduplicação por DOI e similaridade de título + merge
│   └── snowballing.py             # Backward & Forward Snowballing nos Top 5
├── exporters/
│   ├── __init__.py
│   ├── excel_exporter.py          # Exportação .xlsx formatada
│   └── bibtex_exporter.py         # Exportação .bib com chaves únicas e escape LaTeX
└── tests/
    └── test_pipeline.py           # Suíte de testes unitários e de integração (mockada)
```

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Como Usar

### 1. Via Linha de Comando (`argparse`) — Exemplo para Modelos de ML em AMPs (2016+)

```bash
python3 main.py \
  --group1 "antimicrobial peptide,antimicrobial peptides,AMP,AMPs" \
  --group2 "machine learning,deep learning,neural network,transformer,random forest,SVM,graph neural network" \
  --group3 "prediction,classification,classifier,identification,screening" \
  --exclude "narrative review,molecular dynamics,docking" \
  --start-year 2016 \
  --limit 200 \
  --snowballing \
  --email "seu.email@instituicao.edu" \
  --output-dir output \
  --prefix amp_ml_classifiers_2016
```

### 2. Modo Interativo

Execute sem argumentos ou com `--interactive`:

```bash
python3 main.py --interactive
```

### 3. Executando os Testes

```bash
pytest -v
```
