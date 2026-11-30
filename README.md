# ForgeAI: the agent that builds agents

ForgeAI turns **a one-paragraph brief and a folder of documents** into a **working, tested, grounded AI agent**.
It interviews the requester, checks every requirement against the documents, generates the agent definition,
writes its own evaluation set, judges the agent like a QA engineer, fixes the failures with targeted changes
(at most 3 iterations), and hands back an **honest quality report**.

It is built to run unattended on briefs and documents it has never seen, using small open models through Ollama.
It distrusts its own pipeline: every model output that matters is checked deterministically.

* **Backend:** Python 3.11 · FastAPI · Pydantic · SQLAlchemy · PyMuPDF · python-docx · pandas · sentence-transformers · FAISS (+ BM25)
* **Frontend:** Next.js 15 (App Router) · TypeScript · Tailwind · Recharts · Lucide
* **LLMs:** Ollama (default: `qwen2.5:3b` generator, `llama3.2:3b` judge), any OpenAI-compatible API, or Anthropic, selected by configuration
* **Deploy:** Render (API + factory) and Vercel (UI), from the same codebase


## Submission links

| | |
|---|---|
| **Live app** | https://forgeai-henna.vercel.app |
| **Demo video** (4 min 46 s) | https://drive.google.com/file/d/14wx3vvFcgkCzOd1wLF49W9uofF2aRBhe/view?usp=sharing |
| Demo video (backup download) | https://github.com/PragyanshSuman/ForgeAI/releases/download/v1.0/ForgeAI_demo.mp4 |
| **Backend API** (OpenAPI docs) | https://forgeai-backend-303a.onrender.com/docs |
| **Repository** | https://github.com/PragyanshSuman/ForgeAI |

The backend runs on Render's free tier, which sleeps when idle: the first request after a pause can take about a
minute while it wakes up. The committed demo runs are loaded on every start, so the dashboard, reports and agent
playground always have content.

---

## How the 9 core requirements are met

| # | Requirement | Where | How it is kept honest |
|---|---|---|---|
| 1 | Intake interviewer (≤5 questions, requirements doc) | [agents/intake.py](backend/app/agents/intake.py), UI *Intake & requirements*, CLI dialogue | Questions answerable from the documents are dropped; false "missing info" claims are discarded; must-refuse topics the documents cover, or that contradict an in-scope topic, are removed; unattended defaults may not narrow the brief |
| 2 | Groundability guard | [agents/groundability.py](backend/app/agents/groundability.py) | Model "evidence" must exist **verbatim** in the retrieved chunks; claimed support without verifiable quotes is downgraded; duplicate requirements are merged; unsupported requirements become refusals and can't justify a tool |
| 3 | Agent generator (prompt, chunking, retrieval, tools, contract) | [agents/generator.py](backend/app/agents/generator.py), [tool_selector.py](backend/app/agents/tool_selector.py) | Tools need the LLM's proposal **and** a keyword relevance guard **and** their data precondition: an HR agent can't get the weather tool |
| 4 | Eval generator (≥20 cases from the docs) | [evaluators/eval_generator.py](backend/app/evaluators/eval_generator.py), prompts in [backend/prompts/](backend/prompts) | Each case is validated: quote present in the source, facts supported (numbers must match), de-duplicated, no prompt-wording leaks ("the excerpt"); refusal cases must pass an embedding probe **and** an answerability audit on the judge model |
| 5 | Judge | [evaluators/judge.py](backend/app/evaluators/judge.py) | Cross-family LLM judge + deterministic checks; shuffled order with reversed re-judge (position bias); fact-level rubric (verbosity); invented-number detection; a cited answer to an "out-of-scope" case triggers a label audit, so a wrong test label is reported as `eval_defect`, not blamed on the agent |
| 6 | Critic–optimizer loop (≤3 iterations) | [optimizers/](backend/app/optimizers) | 4 agent failure categories → targeted fix to one parameter/section (LLM rewrite first, deterministic rule second, never re-rolled); protected safety lines restored if a rewrite drops them; leak guard against overfitting; suspect test cases never "fixed"; full re-run; regressions reverted; rate-limited iterations discarded, not scored; everything logged |
| 7 | Honest reporting | [services/reporting.py](backend/app/services/reporting.py) | Every number is computed from recorded per-case judgements; remaining failures are listed with reasons; suspect test cases are shown separately, with a secondary score that excludes them (the headline stays strict) |
| 8 | Runnable product (generic chat runner) | [agents/runtime.py](backend/app/agents/runtime.py), UI *Agent playground*, `python -m app.cli chat` | One runtime loads **any** `agent_definition.json`; citations validated against retrieved chunks |
| 9 | Two full demonstrations | [demos/hr_policy_assistant](demos/hr_policy_assistant), [demos/ship_spares_assistant](demos/ship_spares_assistant) | Produced by the real pipeline (CLI, unattended) on a local 3B model; artifacts committed as generated |

**Stretch goals implemented:** human checkpoint (approve or edit requirements before generation), budget
enforcement (LLM-call, token and time caps, plus early stop when iterations stop paying off), web UI, and Render +
Vercel deployment configuration.

Design rationale: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Deployment: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

---

## Run it locally on Windows

Prerequisites: **Python 3.11+**, **Node.js 20+**, **Git**, and about 6 GB free disk for the models.
Commands are for **PowerShell**, run from the repository root.

### 1. LLM: Ollama (local, free)

```powershell
winget install --id Ollama.Ollama -e        # or download from https://ollama.com/download
ollama pull qwen2.5:3b                      # generator (~1.9 GB)
ollama pull llama3.2:3b                     # judge, a different model family (~2.0 GB)
ollama list                                 # both should be listed; Ollama serves on http://localhost:11434
```

> Prefer a hosted model? Skip Ollama and set `LLM_PROVIDER=openai`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`,
> `LLM_MODEL` and `JUDGE_MODEL` in `backend/.env` (examples in [.env.example](backend/.env.example)), or use
> `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`. Hosted models are much faster than CPU inference.
> On a hosted free tier, set `LLM_TOKENS_PER_MINUTE` / `LLM_REQUESTS_PER_MINUTE` a little below the provider's
> per-model limits so runs wait instead of hitting 429s.

### 2. Backend: http://localhost:8000

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1                # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt             # first install downloads torch (CPU) - a few minutes
Copy-Item .env.example .env                 # defaults work with the Ollama setup above
python -m app.cli health                    # checks the generator and judge models are reachable
uvicorn app.main:app --reload --port 8000
```

* Swagger / OpenAPI: **http://localhost:8000/docs**
* Health (with LLM check): http://localhost:8000/api/health?deep=true

On first start the two committed demo runs are imported, so the dashboard and playground have content immediately.

### 3. Frontend: http://localhost:3000

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local           # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev
```

Open **http://localhost:3000**.

### 4. Use it

1. **Create agent**: paste a brief, drop documents (PDF, DOCX, TXT, MD, CSV, or a ZIP), and choose *Interactive*
   (answer the questions, approve the requirements) or *Unattended*.
2. **Execution**: a live view of the 8 pipeline stages, driven by real backend status (polled every 2.5 s).
3. **Intake & requirements**: answer the clarifying questions, review the groundability findings, approve or edit.
4. **Evaluation / Optimization**: scores, charts, per-case details, and the iteration diffs.
5. **Reports & artifacts**: the final report, the agent definition, every artifact, and a ZIP download.
6. **Agent playground**: chat with any generated agent, with citations and refusals.

### Command line (same pipeline, no UI)

```powershell
cd backend
# interactive: asks the clarifying questions in the terminal, shows requirements for approval
python -m app.cli forge --brief "I need an assistant that answers HR policy questions for shore staff" --docs C:\path\to\docs --out ..\runs\my_agent

# unattended (the review scenario): defaults for questions, auto-approve, straight to the report
python -m app.cli forge --brief-file brief.txt --docs C:\path\to\docs --non-interactive --out ..\runs\my_agent

# chat with a generated agent (generic runner)
python -m app.cli chat --definition ..\demos\hr_policy_assistant\agent_definition.json --docs ..\demos\hr_policy_assistant\documents
```

**Expect long runs on a laptop CPU.** Each LLM call takes about 10–60 s, so a full run takes 1–3 hours. With a
hosted provider it takes minutes. Lower `EVAL_TARGET_CASES` (minimum 20) or `MAX_OPTIMIZATION_ITERATIONS` to
shorten it.

---

## Demo runs

Both runs were produced end to end by `python -m app.cli forge --non-interactive` on this repository's code, on
small **open-weight** models hosted on Groq with a judge from a different model family (`qwen/qwen3.8-27b`). The
interviewer's questions were answered with its own suggested defaults, labelled `default` in the requirements. Nothing
in these folders was hand-edited.

* **HR policy assistant**: re-run on the final code with generator **`openai/gpt-oss-120b`** (MoE, about 5B active
  parameters; the 20B model's free-tier daily token quota was exhausted by earlier runs that day), 20 cases and one
  optimizer round to fit the free tier's 8,000 tokens/minute. Its brief deliberately also asks for something the
  documents cannot support (income-tax/TDS calculation) to exercise the groundability guard.
* **Ship-spares procurement assistant**: the earlier run on **`openai/gpt-oss-20b`** (24 cases). It predates the
  latest fixes, so its requirements still list approval-limit guidance as both supported and refused, a
  contradiction the current code removes.

| | HR policy assistant | Ship-spares procurement assistant |
|---|---|---|
| Folder | [demos/hr_policy_assistant](demos/hr_policy_assistant) | [demos/ship_spares_assistant](demos/ship_spares_assistant) |
| Documents | 2 PDF + 1 DOCX | 1 PDF (with an injection string) + 1 DOCX + 1 CSV catalogue |
| Groundability | 5 supported, 0 partial, **1 unsupported** (income tax refused by design) | 1 supported, 3 partial, 0 unsupported; injection text flagged and treated as data |
| Tools attached | none (calculator, weather_forecast, current_datetime rejected) | `csv_lookup` only (calculator, current_datetime, weather rejected) |
| Eval cases | 20 (9 answerable, 6 edge, 5 out-of-scope) | 24 (11 answerable, 7 edge, 6 out-of-scope) |
| Score (strict pass rate) | **85.0 %** (17/20); baseline 85.0 % | **91.7 %** (22/24) |
| By category | answerable 7/9, edge 6/6, out_of_scope 4/5 | answerable 11/11, edge 7/7, out-of-scope 4/6 |
| Groundedness / citation accuracy / refusal accuracy | 0.925 / 1.00 / 0.9 | 0.958 / 1.00 / 0.917 |
| Optimizer iterations | it. 1: regressed (reverted, delta -0.05) | 0: the run's 85 % threshold was met at baseline |
| Suspect test cases | none | (not detected by that code version) |
| Remaining failures | TC008 `wrong_refusal`; TC009 `hallucination`; TC019 `wrong_refusal` | TC020 recommended a supplier instead of refusing (`wrong_refusal`); TC023 out-of-scope sizing question answered (`hallucination`) |
| LLM calls / tokens / wall time | 86 / 139.7k / 17.7 min | 87 / 111.4k / 10.1 min |
| Stop reason | max iterations reached | quality threshold met before iteration 1 |

**Critic–optimizer evidence.** The HR run's `iteration_logs.json` records the loop on the final code. An earlier,
separate loop trace on fully local models is also committed. This run,
[demos/optimizer_trace_ollama](demos/optimizer_trace_ollama), was produced through the interactive API flow
(clarifying questions, then approval with edits, then forge) on local **`qwen2.5:3b`** with a **`llama3.2:3b`** judge and a deliberately thin
one-page document. Its baseline was 70 % (7/10; the tiny document only supports 10 cases, below the 20-case minimum,
so treat it as a loop trace rather than a demo). The critic classified 3 failures as `hallucination`. The optimizer
then rewrote only `prompt_sections.grounding_rules`, twice. Both times the score fell to 60 %, so the change was
reverted to version 0. The loop then stopped after two iterations without gain. `iteration_logs.json` records each
before/after section text, the cases it addressed, newly passing and failing cases, and the revert. The final agent
is honestly reported at 70 %, not the best intermediate number.

An earlier attempt to re-run the hosted demos with a higher threshold was abandoned: Groq's free-tier per-minute token
limit made most agent calls fail after retries, and the runtime recorded those failures as contract violations, so the
scores measured rate limiting, not agent quality. Those results were discarded, not committed, and the bug is fixed:
provider failures now raise `LLMUnavailable`, which is never scored (the case is retried after a cool-down, then the
evaluation aborts or the optimizer iteration is discarded), and an optional client-side throttle keeps runs under
the provider's per-minute limits.

Each folder contains: `documents/`, `requirements.json|md`, `groundability_report.json|md`, `agent_definition.json|md`,
`definitions/v*.json` (version history), `eval_dataset.json`, `evaluations/iteration_*.json`, `evaluation_results.json`,
`iteration_logs.json`, `scorecard.json`, `final_report.json|md`, `budget.json`, `run_status.json`.

Demo documents are fictional and LLM-synthesized. The prompts are in [demos/sources/SYNTHESIS_PROMPTS.md](demos/sources/SYNTHESIS_PROMPTS.md),
and [demos/scripts/build_documents.py](demos/scripts/build_documents.py) renders them to PDF/DOCX. The supplier
register deliberately contains a prompt-injection string to exercise the defences.

To regenerate a demo:

```powershell
cd backend
python -m app.cli forge --brief-file ..\demos\inputs\hr_policy_assistant\brief.txt --docs ..\demos\inputs\hr_policy_assistant\documents --non-interactive --out ..\demos\hr_policy_assistant
```

---

## Tests

```powershell
cd backend
python -m pytest -q                                   # unit tests: scripted LLM, no network, ~5 s
$env:FORGEAI_INTEGRATION="1"; python -m pytest tests/integration -v -s   # real configured LLM (slow on CPU)
cd ..\frontend; npm run typecheck; npm run build
```

Unit tests cover parsing, ZIP safety, chunking, retrieval, requirements, question filtering, groundability
(including the salary-tax example), tool selection, eval validation, judge scoring and bias defences, failure
classification, targeted fixes, the leak guard, the 3-iteration cap, regression revert, definition validation,
the generic runtime (citations, refusals, injection fencing, tools, history), reporting, storage restore, API
validation and error handling. Unit tests mock the LLM; the integration tests do not.

---

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/runs` | create a run from a brief |
| POST | `/api/runs/{id}/documents` | upload files (PDF/DOCX/TXT/MD/CSV/ZIP) |
| POST | `/api/runs/{id}/start` | start the factory (background, 202) |
| GET | `/api/runs/{id}/status` | stage-by-stage progress (poll this) |
| GET | `/api/runs/{id}/requirements` | intake analysis, questions, requirements, groundability |
| POST | `/api/runs/{id}/clarifications` | answer clarifying questions |
| POST | `/api/runs/{id}/approve` | approve or edit requirements (human checkpoint) |
| GET | `/api/runs/{id}/agent` | agent definition + version history |
| GET | `/api/runs/{id}/evaluations` | eval dataset + judged results per iteration |
| GET | `/api/runs/{id}/iterations` | optimization logs + scorecard |
| GET | `/api/runs/{id}/report` | final report (JSON + Markdown) |
| GET | `/api/runs/{id}/artifacts[/{path}]` | list or download artifacts |
| GET | `/api/runs/{id}/download` | ZIP of all artifacts |
| GET | `/api/agents` · POST `/api/agents/{id}/chat` | generated agents · chat |
| GET | `/api/health` · `/api/dashboard` · `/api/tools` | health, stats, tool registry |

Full schema at `/docs`.

---

## Project structure

```
backend/
  app/
    main.py, config.py, cli.py
    api/          routes: runs, agents, system
    agents/       intake, groundability, evidence probes, tool selection, generator, generic runtime
    evaluators/   eval generator, judge, eval runner
    optimizers/   failure fixes + critic-optimizer loop
    retrieval/    chunking, embeddings (MiniLM / TF-IDF), FAISS + BM25 hybrid index
    tools/        csv_lookup, calculator, weather_forecast (Open-Meteo), current_datetime
    services/     pipeline, executor, run state, storage (local/S3), ingestion, reporting, llm providers
    schemas/ models/ core/ utils/
  prompts/        committed generation prompts (intake, guard, generator, eval, judge, optimizer)
  tests/          unit tests + opt-in integration tests
  Dockerfile, requirements.txt, .env.example
frontend/         Next.js app: dashboard, create, run pages, playground
demos/            committed demo runs + synthesized sources + build script
docs/             ARCHITECTURE.md, DEPLOYMENT.md
render.yaml       Render Blueprint (must live at the repo root)
```

## Security notes

Uploads are type/size/magic-byte validated, and ZIPs are checked for traversal and zip bombs. Documents are
treated as untrusted data (injection scan, fencing, tag neutralisation, an explicit system rule). Tools are a closed,
validated, time-boxed registry with no code execution. Secrets come only from environment variables, and the frontend
never receives them.

## Known limitations

* On CPU, a full factory run takes hours. Use a hosted provider for interactive speed.
* A 3B generator and judge are imperfect. The deterministic checks limit the damage, and the report says what still fails.
* Scanned (image-only) PDFs need OCR first, which is not included.
* One factory run executes at a time per backend instance (`MAX_WORKERS`). This was chosen for simplicity on small hosts.
* Frontend dependencies are pinned to patched releases (Next 15.5.29, React 19.1.10). `npm audit` still reports
  the PostCSS copy bundled inside Next. It runs only at build time on the project's own stylesheets, and the fix
  requires the breaking Next 16 upgrade.
