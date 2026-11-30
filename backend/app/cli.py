"""ForgeAI command line.

  python -m app.cli forge --brief "..." --docs path/to/folder [--out demos/my_run] [--non-interactive]
  python -m app.cli chat  --run <run_id>                      # chat with a generated agent
  python -m app.cli chat  --definition agent_definition.json --docs folder
  python -m app.cli health

`forge` uses exactly the same pipeline as the API. Interactive mode asks the clarifying questions in the
terminal (Enter accepts the suggested default) and shows the requirements for approval."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app.config import get_settings


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "sentence_transformers", "urllib3", "httpcore", "faiss"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def cmd_health(_: argparse.Namespace) -> int:
    from app.services.llm.factory import llm_health

    print(json.dumps(llm_health(), indent=2))
    return 0


def cmd_forge(a: argparse.Namespace) -> int:
    from app.models.db import init_db
    from app.schemas.requirements import Clarification, IntakeAnalysis, Requirements
    from app.services import run_state as rs
    from app.services.agents_service import export_run
    from app.services.ingestion import expand_upload
    from app.services.pipeline import FactoryPipeline
    from app.services.reporting import requirements_md
    from app.services.storage import get_storage

    init_db()
    brief = Path(a.brief_file).read_text(encoding="utf-8").strip() if a.brief_file else a.brief
    if not brief:
        print("error: provide --brief or --brief-file", file=sys.stderr)
        return 2
    docs = Path(a.docs)
    if not docs.is_dir():
        print(f"error: {docs} is not a folder", file=sys.stderr)
        return 2
    interactive = not a.non_interactive
    rec = rs.create_run(" ".join(brief.split()), {"auto_answer": not interactive, "require_approval": interactive,
                                                  "auto_approve": not interactive, "cli": True},
                        run_id=a.run_id)
    store = get_storage()
    store.put_text(rec.id, "brief.txt", brief + "\n")
    for f in sorted(docs.iterdir()):
        if f.is_file():
            for name, content in expand_upload(f.name, f.read_bytes()):
                store.put(rec.id, f"documents/{name}", content)
    print(f"\n== ForgeAI run {rec.id} ==\n")
    pipe = FactoryPipeline(rec.id)
    pipe.phase_intake()
    run = rs.get_run(rec.id)
    if run.status == "awaiting_clarification":
        analysis = IntakeAnalysis.model_validate(store.get_json(rec.id, "intake_analysis.json"))
        print(f"\nThe interviewer has {len(analysis.questions)} question(s). Press Enter to accept the suggested answer.\n")
        clar = []
        for i, q in enumerate(analysis.questions, 1):
            print(f"Q{i}. {q.question}\n    (why: {q.why})\n    suggested: {q.suggested_answer}")
            ans = input("    your answer> ").strip()
            clar.append(Clarification(question=q.question, why=q.why, answer=ans or q.suggested_answer or "No preference.",
                                      answered_by="requester" if ans else "default"))
        pipe.phase_requirements(clar)
        run = rs.get_run(rec.id)
    if run.status == "awaiting_approval":
        print("\n" + store.get(rec.id, "requirements.md").decode())
        print(store.get(rec.id, "groundability_report.md").decode())
        ok = input("Approve these requirements and build the agent? [Y/n] ").strip().lower()
        if ok not in ("", "y", "yes"):
            rs.set_status(rec.id, "failed", "requirements rejected by requester")
            print("Stopped.")
            return 1
        req = Requirements.model_validate(store.get_json(rec.id, "requirements.json"))
        req.approved, req.approved_by = True, "requester"
        store.put_json(rec.id, "requirements.json", req)
        store.put_text(rec.id, "requirements.md", requirements_md(req))
        pipe.phase_forge()
        run = rs.get_run(rec.id)
    print(f"\nRun {rec.id} finished with status: {run.status}")
    if run.error:
        print(f"error: {run.error}")
    if a.out:
        out = Path(a.out)
        export_run(rec.id, out)
        print(f"Artifacts exported to {out.resolve()}")
    if store.exists(rec.id, "final_report.md"):
        print("\n" + store.get(rec.id, "final_report.md").decode()[:3000])
    return 0 if run.status == "completed" else 1


def cmd_chat(a: argparse.Namespace) -> int:
    from app.agents.runtime import AgentRuntime
    from app.models.db import init_db
    from app.schemas.agent import AgentDefinition
    from app.services.agents_service import get_runtime
    from app.services.llm.factory import generator_client

    init_db()
    if a.run:
        rt = get_runtime(a.run)
    else:
        if not (a.definition and a.docs):
            print("error: use --run <id> or --definition FILE --docs FOLDER", file=sys.stderr)
            return 2
        d = AgentDefinition.model_validate_json(Path(a.definition).read_text(encoding="utf-8"))
        rt = AgentRuntime(d, Path(a.docs), generator_client())
    d = rt.definition
    print(f"\n{d.name} (v{d.version}) - {d.description}\nTools: {[t.name for t in d.tools] or 'none'}. "
          "Type 'exit' to quit.\n")
    history: list[dict[str, str]] = []
    while True:
        try:
            q = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("exit", "quit"):
            break
        if not q:
            continue
        r = rt.answer(q, history)
        tag = " [REFUSED]" if r.refused else ""
        print(f"\nagent{tag}> {r.answer}")
        if r.citations:
            print("  sources: " + ", ".join(f"{c.source} ({c.chunk_id})" for c in r.citations))
        for t in r.tool_calls:
            print(f"  tool {t.name}({t.arguments}) -> {'ok' if t.ok else t.error}")
        for w in r.warnings:
            print(f"  warning: {w}")
        print()
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": r.answer}]
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="forgeai")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("forge", help="run the factory end to end")
    f.add_argument("--brief")
    f.add_argument("--brief-file")
    f.add_argument("--docs", required=True)
    f.add_argument("--out", help="export all artifacts to this folder")
    f.add_argument("--run-id", default=None)
    f.add_argument("--non-interactive", action="store_true", help="unattended: default answers + auto-approve")
    f.set_defaults(fn=cmd_forge)
    c = sub.add_parser("chat", help="chat with a generated agent")
    c.add_argument("--run")
    c.add_argument("--definition")
    c.add_argument("--docs")
    c.set_defaults(fn=cmd_chat)
    h = sub.add_parser("health", help="check LLM provider connectivity")
    h.set_defaults(fn=cmd_health)
    a = p.parse_args(argv)
    _setup_logging(a.verbose)
    get_settings()
    from app.core.errors import BudgetExceeded, ForgeError, LLMUnavailable

    try:
        return a.fn(a)
    except ForgeError as e:
        # Expected stop conditions (budget, provider outage, bad input) get a clear message, not a traceback.
        # Artifacts written before the stop are kept in the run's storage folder.
        hint = {BudgetExceeded: "raise MAX_RUN_MINUTES / MAX_LLM_CALLS_PER_RUN or lower EVAL_TARGET_CASES",
                LLMUnavailable: "the provider kept failing (rate limit/outage); lower LLM_TOKENS_PER_MINUTE or retry later"
                }.get(type(e), "see the message above")
        print(f"\nForgeAI stopped: {e.message}\nHint: {hint}", file=sys.stderr)
        if a.verbose:
            raise
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
