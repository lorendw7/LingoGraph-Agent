# Running the service

The service is `service.py` (FastAPI). It runs the same agent as `main.py` and answers `POST /words`.
The model is chosen with environment variables (see [.env.example](../.env.example)): Ollama locally,
Google Gemini (free tier) in the cloud.

## 1. Locally, without Docker

```bash
uvicorn service:app --port 8080
curl localhost:8080/health
curl -X POST localhost:8080/words -H "Content-Type: application/json" \
     -d '{"request": "Get 5 easy Spanish words and translate them to English."}'
```

Interactive API docs: http://localhost:8080/docs

Example response (shortened):

```json
{
  "answer": "Here are the translations ...",
  "words": ["mercado", "invertir", "mateo"],
  "translations": [{"source": "mercado", "target": "market"},
                   {"source": "invertir", "target": "to invest"},
                   {"source": "mateo", "target": null}],
  "missing": ["mateo"],
  "tool_calls": [{"name": "get_n_random_words_by_difficulty_level", "args": {"...": "..."}, "error": null},
                 {"name": "translate_words", "args": {"...": "..."}, "error": null}],
  "steps": 5,
  "seconds": 12.23,
  "model": "ollama:qwen3:8b"
}
```

Status codes: `200` with the answer (tool errors such as an unknown language are explained in `answer`
and listed in `tool_calls[].error`); `422` for an empty or too long request, or when the agent passes the
step limit; `503` when the model API fails (for example a rate limit that outlasts the retries).

## 2. In Docker

The image includes `data/*/word-list-cleaned.json`, so run the notebook first.

```bash
docker build -t lingograph-agent .

# With Ollama on this machine:
docker run --rm -p 8080:8080 -e OLLAMA_HOST=http://host.docker.internal:11434 lingograph-agent

# With Gemini (MODEL_PROVIDER, MODEL_NAME, MODEL_API_KEY and MODEL_RPM in .env):
docker run --rm -p 8080:8080 --env-file .env lingograph-agent
```

Checked on 2026-12-03: the image is about 350 MB, runs as a non-root user, contains no `.env`, and on
Linux (where `data/spanish` does not exist but `data/Spanish` does) a request for "spanish" words works.

## 3. Google Cloud Run (not done yet)

Cloud Run scales to zero and has a monthly free allowance, but it **needs a billing account**, and use
beyond the free allowance is charged. Set the budget alert before the first deploy. Every command below
creates resources in your Google Cloud project; run them yourself, one by one.

```bash
# 0. Install the gcloud CLI, then:
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
REGION=asia-northeast1          # pick the region nearest to you

# 1. A budget alert first (email at 50% and 100% of 5 USD; it warns, it does not stop spending).
gcloud billing budgets create --billing-account=YOUR_BILLING_ACCOUNT_ID \
  --display-name="lingograph" --budget-amount=5USD \
  --threshold-rule=percent=0.5 --threshold-rule=percent=1.0

# 2. APIs the deploy needs.
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# 3. The Gemini key in Secret Manager (typed in, so it is not in your shell history or in git).
printf "Gemini API key: " && read -s KEY && printf "%s" "$KEY" | \
  gcloud secrets create gemini-api-key --data-file=- && unset KEY
PROJECT_NUMBER=$(gcloud projects describe "$(gcloud config get-value project)" --format='value(projectNumber)')
gcloud secrets add-iam-policy-binding gemini-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor

# 4. Build from this folder (.gcloudignore keeps data/ in and .env out) and deploy.
gcloud run deploy lingograph-agent --source . --region "$REGION" \
  --min-instances 0 --max-instances 1 --memory 512Mi --timeout 120 \
  --no-allow-unauthenticated \
  --set-env-vars MODEL_PROVIDER=gemini,MODEL_NAME=YOUR_GEMINI_MODEL,MODEL_RPM=10 \
  --set-secrets MODEL_API_KEY=gemini-api-key:latest

# 5. Call it with your own identity (the service is not public).
URL=$(gcloud run services describe lingograph-agent --region "$REGION" --format='value(status.url)')
curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$URL/health"
```

Why these settings:

- `--min-instances 0`: no cost while idle; the first request after a pause waits for a cold start.
- `--max-instances 1` and `MODEL_RPM=10`: one instance can never send more requests per minute than the
  Gemini free tier allows, and a burst of traffic cannot start many paid instances.
- `--no-allow-unauthenticated`: a public URL would let anyone use up the free tier. Make it public only
  with some other limit in front of it.
- The Anki tools (MCP) are local only; `CLANKI_JS` is not set in the cloud.

## Other free hosts

Render and similar hosts build from the GitHub repository, but `data/` is not in git, so the image would
have no word lists. Push the image you built locally to a registry instead and deploy that image.
Free tiers change often; check the current terms before choosing.
