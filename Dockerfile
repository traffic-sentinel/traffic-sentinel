FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 app
COPY alembic.ini ./
COPY analysis analysis
COPY backend backend
COPY config config
COPY data/reference data/reference
COPY frontend frontend
COPY scripts scripts
USER app
EXPOSE 8000
HEALTHCHECK CMD ["python", "-c", "import os,urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.getenv('PORT','8000')}/api/v1/health\", timeout=4)"]
# One worker: rate limits and the sync thread live in this process.
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
