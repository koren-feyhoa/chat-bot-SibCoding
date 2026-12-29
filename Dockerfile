FROM python:3.11.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_PORT=8000 \
    APP_ENV=production
WORKDIR /app
# Dependency installation stays cached when only application code changes.
COPY requirements-api.txt requirements-container.txt ./
RUN pip install --no-cache-dir -r requirements-container.txt \
    && useradd --create-home --uid 10001 app
COPY api.py container_server.py ./
COPY docs/api/openapi.yaml ./docs/api/openapi.yaml
USER 10001:10001
EXPOSE 8000
CMD ["python", "container_server.py"]
