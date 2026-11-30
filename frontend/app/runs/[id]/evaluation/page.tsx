"use client";

import clsx from "clsx";
import { BarChart3, ChevronDown, ChevronRight, FlaskConical, Scale } from "lucide-react";
import { useParams } from "next/navigation";
import { Fragment, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Chip, Empty, ErrorBanner, Loading, MetricBar, ScoreRing } from "@/components/ui";
import { usePolling } from "@/hooks/useApi";
import { useRun, isLive } from "@/hooks/useRun";
import { api } from "@/lib/api";
import { FAILURE_LABELS, pct } from "@/lib/format";
import type { CaseResult, EvalCase } from "@/types";

const COLORS = { answerable: "#60a5fa", out_of_scope: "#a78bfa", edge: "#f59e0b" } as Record<string, string>;
const FAIL_COLORS = { retrieval_miss: "#60a5fa", prompt_defect: "#a78bfa", hallucination: "#fb7185", wrong_refusal: "#f59e0b", eval_defect: "#94a3b8" } as Record<string, string>;
const tooltipStyle = { background: "#0a1020", border: "1px solid rgba(255,255,255,.1)", borderRadius: 12 };

export default function EvaluationPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run } = useRun(id);
  const { data, error, reload } = usePolling(() => api.evaluations(id), { intervalMs: 5000, active: () => isLive(run) }, [id, run?.status]);
  const [iter, setIter] = useState<number | null>(null);
  const [filter, setFilter] = useState<"all" | "failed" | "passed">("all");
  const [open, setOpen] = useState<string | null>(null);

  const runs = data?.results.runs ?? [];
  const finalIter = data?.results.final_iteration ?? runs[runs.length - 1]?.iteration ?? 0;
  const current = runs.find((r) => r.iteration === (iter ?? finalIter)) ?? runs[runs.length - 1];
  const cases = useMemo(() => Object.fromEntries((data?.dataset?.cases ?? []).map((c) => [c.id, c])), [data?.dataset]);

  if (error && !data) return <ErrorBanner message={error} onRetry={reload} />;
  if (!data) return <Loading />;
  if (!data.dataset) return <Empty icon={<FlaskConical className="h-6 w-6" />} title="No evaluation set yet">The eval generator runs after the agent is generated.</Empty>;

  const m = current?.metrics;
  const dist = Object.entries(data.dataset.distribution)
    .filter(([k]) => !k.startsWith("sub:"))
    .map(([k, v]) => ({ name: k, value: v }));
  const catPerf = m ? Object.entries(m.by_category).map(([k, v]) => ({ name: k.replace("_", " "), passed: v.passed, failed: v.total - v.passed })) : [];
  const fails = m ? Object.entries(m.failure_categories).map(([k, v]) => ({ name: FAILURE_LABELS[k] ?? k, key: k, value: v })) : [];
  const rows = (current?.results ?? []).filter((r) => filter === "all" || (filter === "failed" ? !r.passed : r.passed));

  return (
    <div className="space-y-6">
      {runs.length > 1 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-slate-400">Evaluation run:</span>
          {runs.map((r) => (
            <button
              key={r.iteration}
              onClick={() => setIter(r.iteration)}
              className={clsx("rounded-lg border px-3 py-1.5 text-xs", (iter ?? finalIter) === r.iteration ? "border-indigo-400/60 bg-indigo-500/10 text-white" : "border-white/10 text-slate-400 hover:text-slate-200")}
            >
              {r.iteration === 0 ? "Baseline" : `Iteration ${r.iteration}`} · v{r.definition_version} · {pct(r.metrics.overall_score)}
              {r.iteration === finalIter && data.results.final_iteration != null && " ★"}
            </button>
          ))}
        </div>
      )}
      {!current && <Empty title="Judging in progress">Results appear when the first evaluation pass completes.</Empty>}
      {current && m && (
        <>
          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Overall quality">
              <div className="flex items-center gap-6">
                <ScoreRing value={m.overall_score} size={132} label="pass rate" />
                <div className="space-y-1 text-sm">
                  <div className="text-2xl font-semibold text-white">
                    {m.passed}
                    <span className="text-slate-500">/{m.total}</span>
                  </div>
                  <div className="text-slate-400">cases passed</div>
                  <div className="text-xs text-slate-500">{m.failed} failed · avg {m.avg_latency_seconds}s per answer</div>
                </div>
              </div>
            </Card>
            <Card title="Score breakdown" className="lg:col-span-2">
              <div className="grid gap-4 sm:grid-cols-2">
                <MetricBar label="Groundedness" value={m.groundedness} />
                <MetricBar label="Correctness" value={m.correctness} />
                <MetricBar label="Refusal accuracy" value={m.refusal_accuracy} />
                <MetricBar label="Citation accuracy" value={m.citation_accuracy} />
                <MetricBar label="Relevance" value={m.relevance} />
                <MetricBar label="Completeness" value={m.completeness} />
              </div>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Test case distribution">
              <div className="h-56">
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={dist} dataKey="value" nameKey="name" innerRadius={50} outerRadius={80} paddingAngle={3} stroke="none">
                      {dist.map((d) => (
                        <Cell key={d.name} fill={COLORS[d.name] ?? "#64748b"} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={tooltipStyle} />
                    <Legend wrapperStyle={{ fontSize: 12, color: "#94a3b8" }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card title="Pass / fail by category">
              <div className="h-56">
                <ResponsiveContainer>
                  <BarChart data={catPerf} margin={{ left: -25 }}>
                    <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 11 }} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(255,255,255,.03)" }} />
                    <Bar dataKey="passed" stackId="a" fill="#34d399" radius={[0, 0, 0, 0]} />
                    <Bar dataKey="failed" stackId="a" fill="#fb7185" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card title="Failure categories">
              {fails.length === 0 ? (
                <Empty title="No failures in this run" />
              ) : (
                <div className="h-56">
                  <ResponsiveContainer>
                    <BarChart data={fails} layout="vertical" margin={{ left: 20 }}>
                      <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <YAxis type="category" dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} width={100} />
                      <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(255,255,255,.03)" }} />
                      <Bar dataKey="value" radius={[0, 6, 6, 0]}>
                        {fails.map((f) => (
                          <Cell key={f.key} fill={FAIL_COLORS[f.key] ?? "#64748b"} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <Card
            title="Test cases"
            icon={<BarChart3 className="h-4 w-4 text-indigo-300" />}
            actions={
              <div className="flex gap-1 text-xs">
                {(["all", "failed", "passed"] as const).map((f) => (
                  <button key={f} onClick={() => setFilter(f)} className={clsx("rounded-lg px-2.5 py-1", filter === f ? "bg-white/10 text-white" : "text-slate-400")}>
                    {f}
                  </button>
                ))}
              </div>
            }
          >
            <div className="-mx-2 overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th className="w-8" />
                    <th>ID</th>
                    <th>Question</th>
                    <th>Category</th>
                    <th>Expected</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <Fragment key={r.case_id}>
                      <tr className="cursor-pointer hover:bg-white/[0.02]" onClick={() => setOpen(open === r.case_id ? null : r.case_id)}>
                        <td>{open === r.case_id ? <ChevronDown className="h-4 w-4 text-slate-500" /> : <ChevronRight className="h-4 w-4 text-slate-500" />}</td>
                        <td className="font-mono text-xs text-slate-400">{r.case_id}</td>
                        <td className="max-w-md">{r.question}</td>
                        <td>
                          <Chip tone={r.category === "answerable" ? "blue" : r.category === "edge" ? "amber" : "violet"}>{r.category.replace("_", " ")}</Chip>
                          <div className="mt-1 text-[11px] text-slate-500">{r.subcategory}</div>
                        </td>
                        <td className="text-xs text-slate-400">{r.expected_behavior.replace(/_/g, " ")}</td>
                        <td>
                          {r.passed ? <Chip tone="green">pass</Chip> : <Chip tone="red">fail</Chip>}
                          {r.failure_category && <div className="mt-1 text-[11px] text-rose-300">{FAILURE_LABELS[r.failure_category]}</div>}
                        </td>
                      </tr>
                      {open === r.case_id && (
                        <tr>
                          <td colSpan={6} className="bg-ink-950/50">
                            <CaseDetail r={r} c={cases[r.case_id]} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {data.results.judge_bias_controls && (
            <Card title="Judge bias controls" icon={<Scale className="h-4 w-4 text-indigo-300" />}>
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                {Object.entries(data.results.judge_bias_controls).map(([k, v]) => (
                  <div key={k} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                    <dt className="text-xs uppercase tracking-wider text-slate-500">{k.replace(/_/g, " ")}</dt>
                    <dd className="mt-1 text-slate-300">{Array.isArray(v) ? v.join(" · ") : String(v)}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function CaseDetail({ r, c }: { r: CaseResult; c?: EvalCase }) {
  return (
    <div className="grid gap-5 p-2 text-sm lg:grid-cols-2">
      <div className="space-y-3">
        <div>
          <div className="label">Agent answer {r.response.refused && <Chip tone="amber">refused</Chip>}</div>
          <p className="whitespace-pre-wrap text-slate-200">{r.response.answer || "(empty)"}</p>
        </div>
        <div>
          <div className="label">Citations</div>
          <div className="flex flex-wrap gap-1.5">
            {r.response.citations.length ? r.response.citations.map((ci) => <Chip key={ci.chunk_id}>{ci.source} · {ci.chunk_id}</Chip>) : <span className="text-slate-500">none</span>}
          </div>
        </div>
        {r.failure_reason && (
          <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-3 text-rose-200">
            <b>{FAILURE_LABELS[r.failure_category ?? ""]}:</b> {r.failure_reason}
          </div>
        )}
        {r.response.warnings.length > 0 && <div className="text-xs text-amber-300">{r.response.warnings.join(" · ")}</div>}
        <div className="flex flex-wrap gap-2 text-xs">
          {Object.entries(r.scores).map(([k, v]) => (
            <span key={k} className="rounded-md bg-white/[0.05] px-2 py-1 text-slate-300">
              {k}: <b>{pct(v)}</b>
            </span>
          ))}
        </div>
      </div>
      <div className="space-y-3">
        {c && c.expected_facts.length > 0 && (
          <div>
            <div className="label">Expected facts</div>
            <ul className="space-y-1">
              {c.expected_facts.map((f, i) => {
                const fact = (r.checks.facts as any[] | undefined)?.[i];
                return (
                  <li key={i} className="flex gap-2">
                    <span className={clsx("mt-1.5 h-2 w-2 shrink-0 rounded-full", fact ? (fact.present ? "bg-emerald-400" : fact.contradicted ? "bg-rose-400" : "bg-slate-500") : "bg-slate-600")} />
                    <span className="text-slate-300">{f}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
        {c && (
          <div className="text-xs text-slate-400">
            Expected sources: {c.expected_sources.join(", ") || "— (must refuse)"} · difficulty {c.difficulty}
            {c.generation_meta?.rewritten_from && <div className="mt-1">Rewritten from: “{c.generation_meta.rewritten_from}”</div>}
          </div>
        )}
        <div>
          <div className="label">Retrieved ({r.response.retrieved.length})</div>
          <div className="space-y-1 text-xs">
            {r.response.retrieved.map((x) => (
              <div key={x.chunk_id} className="flex gap-2 text-slate-400">
                <span className="font-mono text-slate-500">{x.chunk_id}</span>
                <span className="flex-1 truncate">{x.source}</span>
                <span>{x.score.toFixed(2)}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="text-xs text-slate-500">Judge: {r.checks.judge_mode ?? (r.expected_behavior === "refuse" ? "deterministic refusal check" : "—")}</div>
      </div>
    </div>
  );
}
