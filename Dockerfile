# The SkyDesk API in its own image. The database is NOT in here: it runs in its own container
# (the official postgres image, see docker-compose.yml), so rebuilding the API never touches data.
FROM python:3.12-slim

WORKDIR /app
# Packages first: Docker reuses this layer until requirements-app.txt changes, so code-only
# rebuilds take seconds.
COPY requirements-app.txt .
RUN pip install --no-cache-dir -r requirements-app.txt

COPY src ./src
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1

# Don't run as root inside the container.
RUN useradd --create-home skydesk
USER skydesk

EXPOSE 8000
# One worker only: chats and rate-limit counts live in this process's memory.
CMD ["uvicorn", "skydesk.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
