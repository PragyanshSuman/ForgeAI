# Deploying ForgeAI: Render (backend) + Vercel (frontend)

The same codebase runs locally and in the cloud. Only environment variables change.

```
Browser ──► Vercel (Next.js UI) ──HTTPS──► Render (FastAPI + factory worker thread) ──► LLM provider API
                NEXT_PUBLIC_API_URL                 CORS_ORIGINS = your Vercel URL           (Groq / OpenRouter /
                                                    persistent disk or S3 for artifacts       OpenAI / Anthropic)
```

* **Vercel hosts only the frontend.** It never sees API keys: `NEXT_PUBLIC_API_URL` is the only variable, and it is public.
* **Render hosts the API and runs the factory.** Factory runs execute in a background thread inside the web
  service and are tracked in the database; the UI polls `/api/runs/{id}/status`. No Redis or separate worker is needed.
* **LLM:** Render has no GPU, so use a hosted OpenAI-compatible provider (or Anthropic). Keep the judge on a
  **different model family** from the generator to limit self-preference bias.

---

## 1. Backend on Render

### 1.1 Choose a storage mode

Render's filesystem is **ephemeral**: it is wiped on every deploy and restart. Pick one option:

| Option | Plan | Settings | What survives restarts |
|---|---|---|---|
| **A. Persistent disk** (simplest, the default in `render.yaml`) | Starter or higher | `STORAGE_BACKEND=local`, `STORAGE_DIR=/var/data/artifacts`, `DATABASE_URL=sqlite:////var/data/forgeai.db`, disk mounted at `/var/data` | Everything |
| **B. S3-compatible bucket** (Cloudflare R2, AWS S3, Backblaze B2, MinIO) | Any, including Free | `STORAGE_BACKEND=s3` plus `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | All artifacts. Run history is restored from `run_record.json` snapshots on startup. |

With option B the SQLite database is still ephemeral. On startup ForgeAI recreates run rows from the
`run_record.json` snapshot stored with each run's artifacts. A run that was executing during a restart is marked
`failed (interrupted)`: it is never silently resumed or faked.

The committed demo runs (`demos/`) are baked into the Docker image and re-imported on every startup, so they
are always available.

### 1.2 Memory

`sentence-transformers` + torch need about 1–1.5 GB RAM. On a 512 MB instance, set
`EMBEDDING_PROVIDER=tfidf`: corpus-fitted TF-IDF/LSA vectors, no torch, about 100 MB. Retrieval quality drops a
little but the hybrid BM25 scoring compensates.

### 1.3 Deploy with the Blueprint

1. Push the repository to GitHub.
2. In Render: **New → Blueprint**, then select the repository. Render reads [`render.yaml`](../render.yaml) from the
   repository root. That is why it lives there and not in `backend/`.
3. When prompted, fill in the `sync: false` secrets:
   * `OPENAI_API_KEY`: your provider key (Groq: <https://console.groq.com/keys>)
   * `CORS_ORIGINS`: your Vercel URL, e.g. `https://forgeai.vercel.app` (comma-separate multiple origins; no trailing slash)
   * optional `CORS_ORIGIN_REGEX`, e.g. `https://forgeai-.*\.vercel\.app` for preview deployments
4. Check the model names in `render.yaml` against your provider's current model list (`LLM_MODEL`, `JUDGE_MODEL`).
   Providers rename models often.
5. Deploy. The image installs CPU-only torch and bakes in the embedding model. The first build takes about 5–10 minutes.
6. Verify:
   * `https://<service>.onrender.com/api/health?deep=true`: `llm_ready` must be `true`
   * `https://<service>.onrender.com/docs`: Swagger UI

### 1.4 Deploy manually (without the Blueprint)

New → Web Service → your repo → **Runtime: Docker**, **Dockerfile path** `backend/Dockerfile`, **Docker build context** `.`
(the repository root). Add the environment variables from `render.yaml`, a disk at `/var/data` (option A),
and health check path `/api/health`.

Without Docker (native Python runtime): **Root directory** `backend`, build command
`pip install -r requirements.txt`, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. The whole
repository is still checked out, so the committed demo runs in `demos/` are found automatically.

### 1.5 Provider examples

| Provider | `LLM_PROVIDER` | `OPENAI_BASE_URL` | Example `LLM_MODEL` / `JUDGE_MODEL` |
|---|---|---|---|
| Groq (used for the committed demos) | `openai` | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` / `qwen/qwen3.8-27b`, plus `LLM_REASONING_EFFORT=low`, `JUDGE_REASONING_EFFORT=none`, `LLM_MIN_OUTPUT_TOKENS=4096` |
| OpenRouter | `openai` | `https://openrouter.ai/api/v1` | `qwen/qwen-2.5-7b-instruct` / `meta-llama/llama-3.1-8b-instruct` |
| OpenAI | `openai` | `https://api.openai.com/v1` | any chat model |
| Anthropic | `anthropic` | n/a (`ANTHROPIC_API_KEY`) | e.g. `claude-haiku-5-5`, with a judge from another provider via `JUDGE_PROVIDER` |

Generator and judge can use different providers: `JUDGE_PROVIDER` and `JUDGE_MODEL` are independent settings.

### 1.6 Long runs and timeouts

Factory runs take minutes, but every HTTP request returns immediately: work runs in the background and the
UI polls. `MAX_WORKERS=1` (the default) runs one factory at a time per instance. Additional runs queue in the
thread pool. Budget caps (`MAX_LLM_CALLS_PER_RUN`, `MAX_TOKENS_PER_RUN`, `MAX_RUN_MINUTES`) stop runaway
costs. Free Render instances sleep after inactivity, which kills in-flight runs (they are then marked
interrupted). Use a paid instance for real use.

---

## 2. Frontend on Vercel

1. In Vercel: **Add New → Project**, then import the same repository.
2. **Root Directory: `frontend`** (important). Framework preset: Next.js, detected automatically.
3. Environment variable (Production, and Preview if wanted):
   `NEXT_PUBLIC_API_URL = https://<your-render-service>.onrender.com` (no trailing slash)
4. Deploy, then copy the Vercel URL into Render's `CORS_ORIGINS` and redeploy or restart the Render service.
5. Open the Vercel URL. The sidebar's "Model backend" indicator should be green.

`NEXT_PUBLIC_*` variables are embedded at **build time**. If you change the backend URL, redeploy the frontend.

---

## 3. Checklist and troubleshooting

| Symptom | Fix |
|---|---|
| UI shows "API offline" / network errors | `NEXT_PUBLIC_API_URL` is wrong, or the Render service is sleeping or starting (cold start about 30–60 s) |
| Browser console shows a CORS error | `CORS_ORIGINS` must exactly match the Vercel origin (scheme + host, no trailing slash) |
| Runs fail at "Requirements analysis" with "LLM not configured" | Set `LLM_PROVIDER` and the key. `/api/health?deep=true` shows the exact hint |
| Runs fail with HTTP 404 from the provider | The model name doesn't exist for that provider. Check `LLM_MODEL` / `JUDGE_MODEL` |
| Instance restarts with out-of-memory errors | Use a bigger instance or set `EMBEDDING_PROVIDER=tfidf` |
| Runs and artifacts disappear after a deploy | No disk or S3 configured; see section 1.1 |
| ZIP download fails on very large runs | Artifacts are streamed from storage. Check the disk is mounted and has space |

## 4. Local Docker (optional)

```bash
docker build -f backend/Dockerfile -t forgeai-backend .
docker run -p 8000:8000 --env-file backend/.env -e OLLAMA_BASE_URL=http://host.docker.internal:11434 forgeai-backend
```
