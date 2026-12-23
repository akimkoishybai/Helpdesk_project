FROM python:3.12-slim
RUN groupadd -g 1000 appuser && useradd -u 1000 -g 1000 -m appuser
WORKDIR /app
COPY backup.py .
RUN chown -R appuser:appuser /app
USER appuser
VOLUME ["/data", "/backups"]
ENTRYPOINT ["python", "backup.py"]
