"use client";

import clsx from "clsx";
import { Bot, Download, ExternalLink, FileJson, FileText, Package } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import Markdown from "@/components/Markdown";
import { Card, Chip, Empty, ErrorBanner, KV, List, Loading } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRun } from "@/hooks/useRun";
import { api } from "@/lib/api";
import { bytes } from "@/lib/format";

const KEY_ARTIFACTS = [
  "requirements.md",
  "requirements.json",
  "groundability_report.json",
  "agent_definition.json",
  "agent_definition.md",
  "eval_dataset.json",
  "evaluation_results.json",
  "iteration_logs.json",
  "scorecard.json",
  "final_report.md",
  "final_report.json",
];

export default function ReportsPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run } = useRun(id);
  const artifacts = useApi(() => api.artifacts(id), [id, run?.status]);
  const report = useApi(() => api.report(id).catch(() => null), [id, run?.status]);
  const agent = useApi(() => api.agent(id).catch(() => null), [id, run?.status]);
  const [view, setView] = useState<string>("final_report.md");
  const [content, setContent] = useState<string | null>(null);
  const [tab, setTab] = useState<"report" | "agent" | "files">("report");

  useEffect(() => {
    if (tab !== "files") return;
    setContent(null);
    api
      .artifactText(id, view)
      .then(setContent)
      .catch((e) => setContent(`Error: ${e.message}`));
  }, [id, view, tab]);

  if (artifacts.error) return <ErrorBanner message={artifacts.error} onRetry={artifacts.reload} />;
  if (!artifacts.data) return <Loading />;
  const files = artifacts.data;
  const d = agent.data?.definition;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1 rounded-xl border border-white/10 p-1 text-sm">
          {(["report", "agent", "files"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)} className={clsx("rounded-lg px-3 py-1.5", tab === t ? "bg-white/10 text-white" : "text-slate-400")}>
              {t === "report" ? "Final report" : t === "agent" ? "Agent definition" : "All artifacts"}
            </button>
          ))}
        </div>
        <a href={api.downloadUrl(id)} className="btn-primary">
          <Package className="h-4 w-4" /> Download all (ZIP)
        </a>
      </div>

      {tab === "report" &&
        (report.data ? (
          <Card
            title="final_report.md"
            icon={<FileText className="h-4 w-4 text-indigo-300" />}
            actions={
              <div className="flex gap-2">
                <a className="btn-ghost px-3 py-1.5 text-xs" href={api.artifactUrl(id, "final_report.md")} download>
                  <Download className="h-3.5 w-3.5" /> .md
                </a>
                <a className="btn-ghost px-3 py-1.5 text-xs" href={api.artifactUrl(id, "final_report.json")} download>
                  <Download className="h-3.5 w-3.5" /> .json
                </a>
              </div>
            }
          >
            <Markdown>{report.data.markdown}</Markdown>
          </Card>
        ) : (
          <Empty title="Final report not available yet">It is written after optimization finishes.</Empty>
        ))}

      {tab === "agent" &&
        (d ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Overview" icon={<Bot className="h-4 w-4 text-indigo-300" />}>
              <p className="mb-3 text-sm text-slate-300">{d.description}</p>
              <KV k="Version" v={`v${d.version}`} />
              <KV k="Audience" v={d.target_audience} />
              <KV k="Tone" v={d.tone} />
              <KV k="Generator" v={d.generator_model} />
              <div className="mt-4">
                <div className="label">Tools attached</div>
                {d.tools.length ? d.tools.map((t) => <div key={t.name} className="mb-2 text-sm"><Chip tone="blue">{t.name}</Chip><p className="mt-1 text-xs text-slate-400">{t.reason}</p></div>) : <p className="text-sm text-slate-500">None — the brief needs no tools.</p>}
              </div>
              <div className="mt-4">
                <div className="label">Tools rejected</div>
                {d.rejected_tools.map((t) => (
                  <p key={t.name} className="mb-1 text-xs text-slate-500">
                    <b className="text-slate-400">{t.name}</b>: {t.reason}
                  </p>
                ))}
              </div>
            </Card>
            <Card title="Retrieval & contract">
              <KV k="Chunking" v={`${d.chunking.strategy} · ${d.chunking.chunk_size}/${d.chunking.chunk_overlap}`} />
              <KV k="Embeddings" v={<span className="text-xs">{d.embedding.provider}<br />{d.embedding.model}</span>} />
              <KV k="top_k" v={d.retrieval.top_k} />
              <KV k="min_score" v={d.retrieval.min_score} />
              <KV k="hybrid α (dense)" v={d.retrieval.hybrid_alpha} />
              <KV k="query expansion" v={String(d.retrieval.query_expansion)} />
              <KV k="context budget" v={`${d.retrieval.max_context_chars} chars`} />
              <div className="mt-4">
                <div className="label">Output contract</div>
                <List items={Object.entries(d.output_contract.fields).map(([k, v]) => `${k}: ${v}`)} />
              </div>
              <div className="mt-4">
                <div className="label">Limitations</div>
                <List items={d.limitations} />
              </div>
            </Card>
            <Card title="System prompt">
              <pre className="max-h-[560px] overflow-auto whitespace-pre-wrap rounded-xl bg-ink-950/80 p-4 text-xs leading-relaxed text-slate-300">{d.system_prompt}</pre>
            </Card>
            {agent.data && agent.data.versions.length > 1 && (
              <Card title="Version history" className="lg:col-span-3">
                <div className="flex flex-wrap gap-2">
                  {agent.data.versions.map((v) => (
                    <a key={v.version} href={api.artifactUrl(id, `definitions/v${v.version}.json`)} target="_blank" className="btn-ghost px-3 py-1.5 text-xs" rel="noreferrer">
                      v{v.version} {v.version === d.version && "★ final"} <ExternalLink className="h-3 w-3" />
                    </a>
                  ))}
                </div>
              </Card>
            )}
          </div>
        ) : (
          <Empty title="No agent definition yet" />
        ))}

      {tab === "files" && (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card title={`Artifacts (${files.length})`}>
            <ul className="max-h-[600px] space-y-0.5 overflow-y-auto text-sm">
              {[...files].sort((a, b) => (KEY_ARTIFACTS.indexOf(a.path) + 1 || 99) - (KEY_ARTIFACTS.indexOf(b.path) + 1 || 99)).map((f) => (
                <li key={f.path}>
                  <button
                    onClick={() => setView(f.path)}
                    className={clsx("flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left", view === f.path ? "bg-white/10 text-white" : "text-slate-300 hover:bg-white/[0.04]")}
                  >
                    {f.path.endsWith(".json") ? <FileJson className="h-3.5 w-3.5 shrink-0 text-amber-300" /> : <FileText className="h-3.5 w-3.5 shrink-0 text-blue-300" />}
                    <span className="flex-1 truncate">{f.path}</span>
                    <span className="text-[11px] text-slate-500">{bytes(f.bytes)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Card
            className="lg:col-span-2"
            title={view}
            actions={
              <a className="btn-ghost px-3 py-1.5 text-xs" href={api.artifactUrl(id, view)} download>
                <Download className="h-3.5 w-3.5" /> Download
              </a>
            }
          >
            {content === null ? (
              <Loading />
            ) : /\.(pdf|docx|zip)$/i.test(view) ? (
              <p className="text-sm text-slate-400">Binary file — use Download.</p>
            ) : view.endsWith(".md") ? (
              <Markdown>{content}</Markdown>
            ) : (
              <pre className="max-h-[600px] overflow-auto rounded-xl bg-ink-950/80 p-4 text-xs text-slate-300">{prettyJson(content)}</pre>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

function prettyJson(s: string) {
  try {
    return JSON.stringify(JSON.parse(s), null, 2).slice(0, 200_000);
  } catch {
    return s.slice(0, 200_000);
  }
}
