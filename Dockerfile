# LingoGraph Agent HTTP service.
#
#   docker build -t lingograph-agent .
#   docker run --rm -p 8080:8080 --env-file .env lingograph-agent
#
# The image contains the cleaned word lists from data/, so build it after running the notebook.
# Model settings come from environment variables (see agent/models.py); never bake an API key in.

# Stage 1: build the web page (web/) into static files. Node is not in the final image.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: the service, which also serves the page at "/".
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt

COPY agent/ agent/
COPY main.py service.py ./
COPY data/ data/
COPY --from=web /web/dist web/dist/

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8080
# Cloud Run and most hosts set PORT; the default is 8080.
CMD ["sh", "-c", "exec uvicorn service:app --host 0.0.0.0 --port ${PORT}"]
