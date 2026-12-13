# ---- Build the UI ----
FROM node:24-alpine AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
COPY ui/packages/data/package.json packages/data/
COPY ui/packages/kit/package.json packages/kit/
RUN npm ci
COPY ui/ ./
RUN npm run build

# ---- Run the server ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static \
    FINANCE_DB_PATH=/data/finance.db

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./backend/app
COPY backend/scripts ./backend/scripts
COPY --from=ui /ui/dist ./static

RUN groupadd --system app && useradd --system --gid app --home /app app \
    && mkdir -p /data \
    && chown -R app:app /app /data
USER app

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
