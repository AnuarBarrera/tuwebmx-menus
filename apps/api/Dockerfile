FROM python:3.13-slim

WORKDIR /app

COPY requirements.lock requirements.lock
RUN pip install --no-cache-dir -r requirements.lock

COPY app ./app
COPY alembic.ini alembic.ini
COPY alembic ./alembic

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]