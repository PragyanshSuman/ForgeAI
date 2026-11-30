"use client";

import clsx from "clsx";
import { AlertTriangle, ArrowRight, ListTree, Terminal } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Card, ErrorBanner, Loading, ScoreRing, StageIcon } from "@/components/ui";
import { isLive, useRun } from "@/hooks/useRun";
import { duration, pct } from "@/lib/format";

export default function ExecutionPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run, error, reload } = useRun(id);

  if (error && !run) return <ErrorBanner message={error} onRetry={reload} />;
  if (!run) return <Loading />;
  const live = isLive(run);
  const done = run.stages.filter((s) => s.status === "completed").length;

  return (
    <div className="space-y-6">
      {run.status === "awaiting_clarification" && (
        <Banner tone="amber" title="The interviewer has clarifying questions" href={`/runs/${id}/requirements`} cta="Answer questions">
          The factory is paused until you answer (or accept the suggested defaults).
        </Banner>
      )}
      {run.status === "awaiting_approval" && (
        <Banner tone="amber" title="Requirements ready for your approval" href={`/runs/${id}/requirements`} cta="Review & approve">
          Human checkpoint: review the requirements and groundability findings before the agent is generated.
        </Banner>
      )}
      {run.status === "failed" && run.error && <ErrorBanner message={`Run failed: ${run.error}`} />}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Factory pipeline" icon={<ListTree className="h-4 w-4 text-indigo-300" />} actions={<span className="text-xs text-slate-400">{done}/{run.stages.length} stages complete{live && " · live"}</span>}>
          <ol className="relative space-y-1">
            {run.stages.map((s, i) => (
              <li key={s.key} className="relative flex gap-4 pb-4 last:pb-0">
                {i < run.stages.length - 1 && <span className={clsx("absolute left-[9px] top-7 h-[calc(100%-20px)] w-px", s.status === "completed" ? "bg-emerald-500/40" : "bg-white/10")} />}
                <div className="relative z-10 mt-0.5">
                  <StageIcon status={s.status} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className={clsx("font-medium", s.status === "pending" ? "text-slate-500" : "text-white")}>
                      {i + 1}. {s.label}
                    </span>
                    <span className="text-xs text-slate-500">{duration(s.started_at, s.status === "running" ? null : s.finished_at)}</span>
                  </div>
                  {s.message && <p className={clsx("mt-0.5 break-words text-sm", s.status === "failed" ? "text-rose-300" : "text-slate-400")}>{s.message}</p>}
                  {s.status === "running" && s.progress && (
                    <div className="mt-2">
                      <div className="mb-1 flex justify-between text-[11px] text-slate-500">
                        <span>{s.progress.label}</span>
                        <span>
                          {s.progress.done}/{s.progress.total}
                        </span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                        <div className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all" style={{ width: `${(100 * s.progress.done) / Math.max(1, s.progress.total)}%` }} />
                      </div>
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </Card>

        <div className="space-y-6">
          <Card title="Quality">
            <div className="flex items-center gap-5">
              <ScoreRing value={run.metrics?.final_score ?? null} label="final" />
              <div className="space-y-1 text-sm">
                <div className="text-slate-400">
                  Initial: <span className="text-slate-200">{pct(run.metrics?.initial_score)}</span>
                </div>
                <div className="text-slate-400">
                  Passed: <span className="text-slate-200">{run.metrics?.passed ?? "—"}/{run.metrics?.total ?? "—"}</span>
                </div>
                <div className="text-slate-400">
                  Iterations: <span className="text-slate-200">{run.metrics?.iterations ?? "—"}</span>
                </div>
              </div>
            </div>
            {run.status === "completed" && (
              <Link href={`/runs/${id}/evaluation`} className="mt-4 inline-flex items-center gap-1 text-sm text-indigo-300 hover:underline">
                Evaluation details <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </Card>
          {run.metrics?.budget && (
            <Card title="Budget used">
              <div className="space-y-1.5 text-sm text-slate-300">
                <div>
                  LLM calls: <b className="text-white">{run.metrics.budget.llm_calls}</b> / {run.metrics.budget.limits.max_calls}
                </div>
                <div>
                  Tokens: <b className="text-white">{run.metrics.budget.total_tokens.toLocaleString()}</b>
                </div>
                <div>
                  Model time: <b className="text-white">{Math.round(run.metrics.budget.elapsed_seconds / 60)} min</b>
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>

      <Card title="Execution log" icon={<Terminal className="h-4 w-4 text-indigo-300" />}>
        <div className="max-h-96 overflow-y-auto rounded-xl bg-ink-950/80 p-4 font-mono text-xs leading-relaxed">
          {[...run.events].reverse().map((e, i) => (
            <div key={i} className="flex gap-3">
              <span className="shrink-0 text-slate-600">{e.t.slice(11, 19)}</span>
              <span className="w-28 shrink-0 truncate text-indigo-300/80">{e.stage}</span>
              <span className={clsx("break-words", /fail|error|warning/i.test(e.msg) ? "text-amber-300" : "text-slate-300")}>{e.msg}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function Banner({ tone, title, children, href, cta }: { tone: "amber"; title: string; children: React.ReactNode; href: string; cta: string }) {
  return (
    <div className={clsx("flex flex-col gap-3 rounded-2xl border p-5 sm:flex-row sm:items-center sm:justify-between", tone === "amber" && "border-amber-500/30 bg-amber-500/10")}>
      <div className="flex gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
        <div>
          <div className="font-medium text-amber-100">{title}</div>
          <div className="text-sm text-amber-200/80">{children}</div>
        </div>
      </div>
      <Link href={href} className="btn-primary shrink-0">
        {cta}
      </Link>
    </div>
  );
}
