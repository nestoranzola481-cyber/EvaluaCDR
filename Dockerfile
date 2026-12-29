FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    EVALUACDR_DATA_DIR=/app/data \
    EVALUACDR_DEBUG=0 \
    EVALUACDR_COOKIE_SECURE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./backend/app
COPY frontend ./frontend
COPY catalogs ./catalogs
COPY wsgi.py .

RUN mkdir -p /app/data/documentos && chmod 700 /app/data

EXPOSE 8080

CMD ["sh", "-c", "gunicorn wsgi:app --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads 4 --timeout 60"]
