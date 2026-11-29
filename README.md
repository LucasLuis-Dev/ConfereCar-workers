# ConfereCar Workers (`ConfereCar-workers`)

Workers assíncronos em **Python 3.11+** do **ConfereCar** (Database-per-Service + Event-Driven via RabbitMQ):

- **`pricing`**: coleta semanal de peças confiáveis (API Mercado Livre) e Tabela FIPE, remoção estatística de outliers (IQR), mediana da cesta de manutenção (`pricing_db`) e publicação de `MaintenanceBasketUpdated` / `FipePriceUpdated`.
- **`knowledge`**: pipeline ETL + LLM (YouTube / Reddit `r/carros`), clusterização semântica por consenso (`pgvector` em `knowledge_db`), fila `PENDING_REVIEW` (Directus) e publicação de `KnowledgeApproved`.
- **`advisor`**: reservado para a Fase 2 (RAG).

## 1. Setup Local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

## 2. Migrations (Alembic)

Com o `ConfereCar-infra` rodando (`localhost:5433`):

```powershell
.\.venv\Scripts\alembic.exe -c migrations/pricing/alembic.ini upgrade head
.\.venv\Scripts\alembic.exe -c migrations/knowledge/alembic.ini upgrade head
```

## 3. Testes e CLI

```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe -m conferecar_workers.pricing.cli --help
.\.venv\Scripts\python.exe -m conferecar_workers.knowledge.cli --help
```
