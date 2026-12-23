FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_PATH=/data/helpdesk.db

WORKDIR /srv/worker

RUN useradd --uid 1000 --create-home appuser

COPY worker.py .

USER appuser
CMD ["python", "worker.py"]
