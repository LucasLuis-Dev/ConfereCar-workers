FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml README.md ./
COPY src/ src/
COPY migrations/ migrations/

RUN pip install --no-cache-dir .

CMD ["python", "-m", "conferecar_workers.pricing.cli", "--help"]
