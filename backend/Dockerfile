FROM public.ecr.aws/docker/library/python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN mkdir -p app scripts && \
    pip install --upgrade pip && \
    pip install . && \
    rm -rf app scripts /usr/local/lib/python*/site-packages/marketelite_backend*

COPY app ./app
COPY scripts ./scripts
COPY alembic.ini ./alembic.ini

EXPOSE 8100

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8100"]
