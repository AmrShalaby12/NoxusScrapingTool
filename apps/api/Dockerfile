FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev curl && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser
COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip && pip install -r /tmp/requirements.txt
COPY apps/api /app
COPY apps/actors /opt/actors
RUN mkdir -p /output && chown -R appuser:appuser /app /output
USER appuser
EXPOSE 8000

