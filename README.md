# ConfereCar Workers (`ConfereCar-workers`)

Workers assíncronos em **Python 3.11+** da plataforma **ConfereCar**, responsáveis por coleta de preços/FIPE, extração estruturada de conhecimento via LLM e consolidação por consenso vetorial (`pgvector`).

- **Documentação global e ADRs:** [ConfereCar-infra](https://github.com/LucasLuis-Dev/ConfereCar-infra)

## 1. Visão dos Pipelines

```mermaid
flowchart LR
    ML["API Mercado Livre"] --> Pricing["pricing-worker"]
    FIPE["Tabela FIPE"] --> Pricing
    Pricing -->|IQR + Mediana| PricingDB[("pricing_db")]
    Pricing -->|MaintenanceBasketUpdated / FipePriceUpdated| RMQ["RabbitMQ (conferecar.events)"]

    YT["YouTube Data API v3 + Transcrições"] --> Knowledge["knowledge-worker"]
    RD["Reddit r/carros"] --> Knowledge
    Knowledge -->|Structured Output| LLM["Gemini / OpenAI"]
    LLM -->|Embeddings + Consenso| KnowledgeDB[("knowledge_db + pgvector")]
    KnowledgeDB <-->|Revisão PENDING_REVIEW| Directus["Directus"]
    Knowledge -->|KnowledgeApproved| RMQ
```

## 2. Estrutura de Módulos

```text
src/conferecar_workers/
├── common/
│   ├── config.py             # Settings via Pydantic
│   ├── events.py             # Envelope padrão de eventos (event_id, correlation_id, etc.)
│   ├── logging.py            # Logging estruturado
│   └── messaging.py          # Publisher RabbitMQ (topic exchange conferecar.events)
├── pricing/
│   ├── cli.py                # CLI de coleta e consolidação de cesta/FIPE
│   ├── service.py            # Orquestração da coleta e emissão de eventos
│   ├── clients/
│   │   ├── fipe.py           # Cliente da Tabela FIPE
│   │   └── mercadolivre.py   # Cliente oficial Mercado Livre (marcas confiáveis)
│   ├── db/                   # Models e session SQLAlchemy (schema pricing_db)
│   └── domain/
│       └── statistics.py     # Remoção de outliers via IQR e cálculo da mediana
├── knowledge/
│   ├── cli.py                # CLI do pipeline ETL + LLM
│   ├── service.py            # Orquestração, persistência e emissão de KnowledgeApproved
│   ├── collectors/
│   │   ├── youtube.py        # Metadados/comentários (YouTube Data API) + fallback de transcrição
│   │   └── reddit.py         # Coleta de tópicos/relatos em r/carros
│   ├── llm/
│   │   └── extractor.py      # Extração JSON estruturada e embeddings (Gemini/OpenAI)
│   ├── db/                   # Models e session SQLAlchemy + pgvector (schema knowledge_db)
│   └── domain/
│       ├── schemas.py        # Schemas Pydantic dos rascunhos/defeitos
│       └── consensus.py      # Clusterização semântica por similaridade de embeddings
└── advisor/                  # Reservado para Fase 2 (RAG: Consultor e Avaliador de Anúncios)
```

## 3. Regras de Negócio e Resiliência

- **Cesta de manutenção (`pricing`):**
  - Filtra apenas marcas confiáveis (ex.: `Cofap`, `Nakata`, `Bosch`, `Valeo`, `LuK`, `Sachs`, `Mahle`, `NGK`).
  - Remove outliers automaticamente via **IQR (Interquartile Range)** e calcula a **mediana** antes de publicar `MaintenanceBasketUpdated`.
  - Outliers limítrofes ficam disponíveis para moderação manual no **Directus**.
- **Conhecimento automotivo (`knowledge`):**
  - Usa **YouTube Data API v3** para metadados e comentários com fallback gracioso quando transcrições não estão disponíveis.
  - Extrai defeitos crônicos, consumo e itens de checklist em JSON estrito via **Gemini** (padrão) ou **OpenAI**.
  - Agrupa relatos semanticamente em `knowledge_db` (`pgvector`) gerando rascunhos `PENDING_REVIEW` para revisão humana no **Directus** antes da publicação do evento `KnowledgeApproved`.

## 4. Setup Local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

## 5. Variáveis de Ambiente (`.env.example`)

| Variável | Descrição |
| :--- | :--- |
| `PRICING_DB_URL` | Conexão SQLAlchemy para `pricing_db` (`localhost:5433` em dev). |
| `KNOWLEDGE_DB_URL` | Conexão SQLAlchemy para `knowledge_db` (`localhost:5433` em dev). |
| `RABBITMQ_URL` | URL AMQP do RabbitMQ local. |
| `RABBITMQ_EVENTS_EXCHANGE` | Topic exchange (padrão: `conferecar.events`). |
| `MERCADOLIVRE_ACCESS_TOKEN` | Token oficial da API do Mercado Livre (opcional em testes locais). |
| `YOUTUBE_API_KEY` | Chave oficial da YouTube Data API v3. |
| `LLM_PROVIDER` | `gemini` (padrão) ou `openai`. |
| `GEMINI_API_KEY` / `GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL` | Configuração Gemini (`gemini-flash-lite-latest`, `gemini-embedding-001`). |
| `OPENAI_API_KEY` / `LLM_MODEL` / `EMBEDDING_MODEL` | Configuração alternativa OpenAI. |
| `EMBEDDING_DIMENSIONS` | Dimensão vetorial (padrão: `1536`). |

> Nunca versione o arquivo `.env` com chaves reais.

## 6. Migrations (Alembic)

Com o `ConfereCar-infra` ativo (`localhost:5433`):

```powershell
.\.venv\Scripts\alembic.exe -c migrations/pricing/alembic.ini upgrade head
.\.venv\Scripts\alembic.exe -c migrations/knowledge/alembic.ini upgrade head
```

## 7. Testes e CLIs

```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe -m conferecar_workers.pricing.cli --help
.\.venv\Scripts\python.exe -m conferecar_workers.pricing.cli run-monthly --mode fipe --limit 5 --dry-run
.\.venv\Scripts\python.exe -m conferecar_workers.knowledge.cli --help
```

## 8. Rotina Mensal Automática (GitHub Actions)

O workflow `.github/workflows/monthly-pricing-sync.yml` roda todo **dia 5 às 06:00 UTC** (após a publicação mensal da Tabela FIPE) e também pode ser disparado manualmente via `workflow_dispatch` (opções `mode`, `limit` e `dry_run`).

Secrets necessários no repositório `ConfereCar-workers`:
- `CONFERECAR_API_BASE_URL`: URL pública da `ConfereCar-api` (ex.: Render).
- `WORKER_SYNC_SECRET`: mesmo segredo configurado na variável `WORKER_SYNC_SECRET` da `ConfereCar-api`.
- `MERCADOLIVRE_ACCESS_TOKEN` *(opcional)*: token OAuth do Mercado Livre para atualizar cestas de peças.
- `FIPE_API_TOKEN` *(opcional)*: token da Parallelum FIPE v2 para limite maior de requisições.
