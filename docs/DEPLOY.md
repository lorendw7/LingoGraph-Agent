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

The web page is served at http://localhost:8080/ once it is built (`cd web && npm ci && npm run build`).
While changing it, `npm run dev` in `web/` serves it at http://localhost:5173 and sends the API calls to
the service on port 8080.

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
# --env-file reads every line literally: one value per name, and no "# comment" after a value.
```

The image also builds the web page (a Node stage; Node itself is not in the final image), so
http://localhost:8080/ shows it.

Checked on 2026-12-03: the image is about 350 MB (about 400 MB on 2026-12-04 with the web page), runs as a non-root user, contains no `.env`, and on
Linux (where `data/spanish` does not exist but `data/Spanish` does) a request for "spanish" words works.

## 3. Google Cloud Run (deployed 2026-12-03)

Cloud Run scales to zero and has a monthly free allowance, but it **needs a billing account**, and use
beyond the free allowance is charged. Set the budget alert before the first deploy. Every command below
creates resources in your Google Cloud project; run them yourself, one by one.

**Use a separate project for Cloud Run, not the one your Gemini key belongs to** (AI Studio creates one
called "Default Gemini Project"). Cloud Run needs billing on its project, and a Gemini key whose project
has billing is on the paid tier, so every Gemini call would be charged. Keep billing off on the key's
project; the key works from any project.

```bash
# 0. Install the gcloud CLI, then:
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
REGION=asia-northeast1          # pick the region nearest to you

# 1. A budget alert first (email at 50% and 100% of about 5 USD; it warns, it does not stop spending).
#    The amount must be in the billing account's own currency, or the API answers INVALID_ARGUMENT:
gcloud billing accounts describe YOUR_BILLING_ACCOUNT_ID --format='value(currencyCode)'   # e.g. JPY
gcloud services enable billingbudgets.googleapis.com
gcloud billing budgets create --billing-account=YOUR_BILLING_ACCOUNT_ID \
  --display-name="lingograph" --budget-amount=800JPY \
  --threshold-rule=percent=0.5 --threshold-rule=percent=1.0 \
  --filter-projects="projects/$(gcloud config get-value project)" \
  --billing-project="$(gcloud config get-value project)"
# On a brand-new project this can fail with "permission ... serviceusage.services.use" for a while,
# even for the owner. Wait and run it again, or create the budget in the Cloud Console
# (Billing -> Budgets & alerts).

# 2. APIs the deploy needs.
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# 3. The Gemini key in Secret Manager (typed in, so it is not in your shell history or in git).
printf "Gemini API key: " && read -s KEY && printf "%s" "$KEY" | \
  gcloud secrets create gemini-api-key --data-file=- && unset KEY
#    In Windows PowerShell, from the project folder, taking the key from .env (a pipe would add a
#    newline to the key, so it goes through a temporary file):
#    $key = (Select-String -Path .env -Pattern '^\s*MODEL_API_KEY=(\S+)').Matches[0].Groups[1].Value
#    $f = New-TemporaryFile; [IO.File]::WriteAllText($f, $key)
#    gcloud secrets create gemini-api-key --data-file="$f"; Remove-Item $f; Remove-Variable key
PROJECT_NUMBER=$(gcloud projects describe "$(gcloud config get-value project)" --format='value(projectNumber)')
gcloud secrets add-iam-policy-binding gemini-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor

# 4. Build from this folder (.gcloudignore keeps data/ in and .env out) and deploy.
gcloud run deploy lingograph-agent --source . --region "$REGION" \
  --min-instances 0 --max-instances 1 --memory 512Mi --timeout 120 \
  --no-allow-unauthenticated \
  --set-env-vars MODEL_PROVIDER=gemini,MODEL_NAME=gemini-3.5-flash-lite,MODEL_RPM=10 \
  --set-secrets MODEL_API_KEY=gemini-api-key:latest

# Which model: the evaluation measured gemini-3.8-flash, but on 2026-12-03 the free tier answered
# "This model is currently experiencing high demand" for it (gemini-3.5-flash timed out), while
# gemini-3.5-flash-lite answered at once. (The name gemini-2.5-flash works too, but the API serves it
# with gemini-3.5-flash-lite and ignores its temperature and thinking settings, so use the real name.)
# The agent works with it (all translations accepted in the translation eval), but the agent eval has
# not been run on it. To switch later without rebuilding:
#   gcloud run services update lingograph-agent --region "$REGION" --update-env-vars MODEL_NAME=gemini-3.8-flash
# The service logs the provider's error message (Cloud Run -> lingograph-agent -> Logs) when it answers 503.

# 5. Call it with your own identity (the service is not public). More ways below.
URL=$(gcloud run services describe lingograph-agent --region "$REGION" --format='value(status.url)')
curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$URL/health"
```

### Calling the deployed service

The service gets a fixed URL such as `https://lingograph-agent-xxxxx-an.a.run.app`. Because it was
deployed with `--no-allow-unauthenticated`, opening that URL in a browser gives **403**: every request
must carry a Google identity that is allowed to call it. All of these need the gcloud CLI and
`gcloud auth login`.

**A local proxy (easiest, also for the browser).** It adds your identity to every request:

```bash
gcloud run services proxy lingograph-agent --region "$REGION" --port 8080
# If your gcloud version does not know this command: gcloud beta run services proxy ...
```

The first time, gcloud asks to install the `cloud-run-proxy` component: run the command in a normal
terminal and answer `Y` (it cannot install it in a non-interactive shell).

While it runs, http://localhost:8080/ is the web page, http://localhost:8080/docs is the interactive API
page ("Try it out" on `POST /words`), and scripts can call `http://localhost:8080/words`. Ctrl+C stops it.

**Direct calls with an identity token (for scripts).** A token is valid for about an hour.

```bash
URL=$(gcloud run services describe lingograph-agent --region "$REGION" --format='value(status.url)')
curl -X POST "$URL/words" -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
     -H "Content-Type: application/json" \
     -d '{"request": "Get 5 easy Spanish words and translate them to English."}'
```

The same in PowerShell:

```powershell
$url = gcloud run services describe lingograph-agent --region asia-northeast1 --format="value(status.url)"
$token = gcloud auth print-identity-token
Invoke-RestMethod -Uri "$url/words" -Method Post -Headers @{Authorization = "Bearer $token"} `
  -ContentType "application/json" -Body '{"request": "Get 5 easy Spanish words and translate them to English."}'
```

**Letting someone else call it.** Give their Google account the invoker role; they then use one of the
two ways above with their own login:

```bash
gcloud run services add-iam-policy-binding lingograph-agent --region "$REGION" \
  --member="user:THEIR_EMAIL" --role=roles/run.invoker
```

**Why not make it public?** With `--allow-unauthenticated` anyone with the URL could call it, and
every call uses your Gemini quota (10 requests a minute on the free tier), or your money on the paid
tier. Make it public only after adding a limit in front of it, such as an access key checked by the
service or an API gateway with rate limiting.

After a quiet period the first request waits a few extra seconds for a cold start
(`--min-instances 0`).

### Request logs

Every `POST /words` writes one JSON line to stdout (`log_request` in `service.py`). Cloud Run stores it as
a structured log entry: `severity` becomes the entry's level (INFO for 200, WARNING for 422, ERROR for
503) and every other field can be filtered. A real entry:

```json
{"message": "POST /words 200 in 13.68s, 3 steps", "request": "Get 5 words in French.",
 "model": "gemini:gemini-3.5-flash-lite", "status": 200, "seconds": 13.68, "steps": 3,
 "tools": ["get_n_random_words"], "tool_errors": 1, "words": 0, "missing": 0,
 "tokens": {"input": 1757, "output": 60}}
```

`tokens` covers every model call of the request, including the one inside `translate_words`. A failed
request has `error` (the exception type) instead of `steps` and the tool fields; the provider's own
message is in the ERROR entry just before it.

In the Cloud Console: Cloud Run → `lingograph-agent` → Logs, or Logs Explorer with a filter such as
`jsonPayload.status = 503`. From the command line (tested in PowerShell; **put spaces around `>` and `<`**,
or Windows reads them as a file redirect):

```bash
# The last 10 requests as a table
gcloud logging read 'resource.type = "cloud_run_revision" AND resource.labels.service_name = "lingograph-agent" AND jsonPayload.status = 200' \
  --limit 10 --format="table(timestamp, severity, jsonPayload.seconds, jsonPayload.steps, jsonPayload.tokens.input, jsonPayload.tokens.output, jsonPayload.tool_errors, jsonPayload.request)"

# Failed requests, and expensive ones
gcloud logging read 'resource.type = "cloud_run_revision" AND jsonPayload.status = 503' --limit 10
gcloud logging read 'resource.type = "cloud_run_revision" AND jsonPayload.tokens.output > 2000' \
  --limit 10 --format="value(jsonPayload.message, jsonPayload.tokens.output)"
```

The service runs on your own data only, so the request text is logged (cut to 200 characters). Logs are
kept 30 days.

Why these settings:

- `--min-instances 0`: no cost while idle; the first request after a pause waits for a cold start.
- `--max-instances 1` and `MODEL_RPM=10`: one instance can never send more requests per minute than the
  Gemini free tier allows, and a burst of traffic cannot start many paid instances.
- `--no-allow-unauthenticated`: a public URL would let anyone use up the free tier. Make it public only
  with some other limit in front of it.
- The Anki tools (MCP) are local only; `CLANKI_JS` is not set in the cloud.

### What it costs

For one person using it, it should stay at $0, but only inside the free allowances. Anything above
them is charged to the billing account, and the budget alert only sends email; it does not stop
anything. Free allowances per billing account per month, from
[Google Cloud's free tier page](https://docs.cloud.google.com/free/docs/free-cloud-features) (read
2026-12-03; Google can change them with 30 days' notice):

| Service | Free each month | This project |
| --- | --- | --- |
| Cloud Run (request-based billing) | 2 million requests, 180,000 vCPU-seconds, 360,000 GB-seconds, 1 GB egress from North America | About 15 vCPU-seconds and 7.5 GB-seconds per request (15 s on 1 vCPU, 512 MiB), so roughly **12,000 requests** before the CPU allowance runs out |
| Cloud Build | 2,500 build-minutes (e2-standard-2) | A few minutes per deploy |
| Secret Manager | 6 active secret versions, 10,000 access operations | 1 secret |
| Artifact Registry | **0.5 GB storage** | The image is about 400 MB uncompressed: a few deploys can go over |

Gemini itself is billed separately: $0 on the free tier, about $0.009 per request on the paid tier (see
[eval/RESULTS.md](../eval/RESULTS.md#stage-3-local-model-vs-gemini)).

Artifact Registry is the one most likely to cost something, because every `gcloud run deploy --source`
stores a new image in the `cloud-run-source-deploy` repository and keeps the old ones. Keep only the
two newest (never delete the image the running service uses):

```bash
cat > cleanup-policy.json <<'EOF'
[
  {"name": "keep-two-newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
  {"name": "delete-the-rest", "action": {"type": "Delete"}, "condition": {"tagState": "any"}}
]
EOF
# --dry-run first: it only reports what would be deleted. Run it again without --dry-run to apply.
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location="$REGION" --policy=cleanup-policy.json --dry-run

# See what is stored and how big it is:
gcloud artifacts docker images list \
  "$REGION-docker.pkg.dev/$(gcloud config get-value project)/cloud-run-source-deploy" --include-tags
```

A "Keep" rule always wins over a "Delete" rule, so the two newest images stay. Check the result in the
Cloud Console (Artifact Registry → `cloud-run-source-deploy`) after the first cleanup.

## Evaluation on GitHub Actions

[.github/workflows/eval.yml](../.github/workflows/eval.yml) runs the translation evaluation (the
English → Chinese test set in `eval/translation/`) on a Gemini model. It only runs when started by hand,
because each run uses the free tier's daily quota (about 12 requests; some models allow only 20 a day).

1. Add the Gemini key as a repository secret, once. GitHub stores it encrypted and hides it in logs.
   On the website: Settings → Secrets and variables → Actions → New repository secret, name
   `MODEL_API_KEY`. Or from the project folder (it asks for the value, so the key is not in your shell
   history):

   ```bash
   gh secret set MODEL_API_KEY
   ```

2. Actions → eval → Run workflow. Choose the model (default `gemini-3.5-flash-lite`) and the smallest
   share of accepted translations (default `0.95`). Or: `gh workflow run eval -f model=gemini-3.8-flash`.

The run page shows the summary; the raw runs are kept as an artifact for 90 days. The run fails when
fewer translations than the minimum are accepted, or when the key is missing. The agent evaluation does
not run here, because it needs the word lists in `data/`, which are not in git.

## Other free hosts

Render and similar hosts build from the GitHub repository, but `data/` is not in git, so the image would
have no word lists. Push the image you built locally to a registry instead and deploy that image.
Free tiers change often; check the current terms before choosing.
