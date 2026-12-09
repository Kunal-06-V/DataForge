FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STORAGE_DIR=/var/lib/dataforge
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && \
    groupadd --system dataforge && useradd --system --gid dataforge --create-home dataforge && \
    mkdir -p /var/lib/dataforge && chown dataforge:dataforge /var/lib/dataforge
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
USER dataforge
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
