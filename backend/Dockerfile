FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENGINE_MODE=browser \
    PORT=8000

WORKDIR /app/backend

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic
COPY backend/app /app/backend/app
COPY backend/config/providers.example.toml /app/backend/config/providers.example.toml

RUN pip install --no-cache-dir .

COPY data/eco /app/data/eco
COPY data/openings/*.json /app/data/openings/
COPY data/openings/repertoire.yml /app/data/openings/repertoire.yml

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
