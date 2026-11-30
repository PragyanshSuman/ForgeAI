"use client";

import { ArrowDownRight, ArrowRight, ArrowUpRight, GitCommitVertical, Minus, TrendingUp } from "lucide-react";
import { useParams } from "next/navigation";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Chip, Empty, ErrorBanner, Loading } from "@/components/ui";
import { usePolling } from "@/hooks/useApi";
import { isLive, useRun } from "@/hooks/useRun";
import { api } from "@/lib/api";
import { FAILURE_LABELS, pct } from "@/lib/format";
import type { IterationLog } from "@/types";

const tooltipStyle = { background: "#0a1020", border: "1px solid rgba(255,255,255,.1)", borderRadius: 12 };

function fmt(v: unknown): string {
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

export default function OptimizationPage() {
  const { id } = useParams<{ id: string }>();
  const { data: run } = useRun(id);
  const { data, error, reload } = usePolling(() => api.iterations(id), { intervalMs: 5000, active: () => isLive(run) }, [id, run?.status]);

  if (error && !data) return <ErrorBanner message={error} onRetry={reload} />;
  if (!data) return <Loading />;
  const { scorecard, logs } = data;
  if (!scorecard.length && !logs.length)
    return <Empty icon={<TrendingUp className="h-6 w-6" />} title="No optimization history yet">The critic–optimizer starts after the baseline evaluation.</Empty>;

  const chart = scorecard.map((s) => ({ name: s.iteration === 0 ? "Baseline" : `Iter ${s.iteration}`, score: Math.round(s.score * 100), kept: s.kept }));
  const slots = [0, 1, 2, 3].map((i) => scorecard.find((s) => s.iteration === i));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {slots.map((s, i) => (
          <div key={i} className="card p-5">
            <div className="text-xs uppercase tracking-wider text-slate-400">{i === 0 ? "Initial score" : `Iteration ${i}`}</div>
            <div className="mt-2 text-3xl font-semibold text-white">{s ? pct(s.score) : "—"}</div>
            <div className="mt-1 text-xs text-slate-500">{s ? (s.kept ? `v${s.version} · kept` : `v${s.version} · reverted`) : i === 0 ? "" : "not run"}</div>
          </div>
        ))}
      </div>

      <Card title="Score trajectory" icon={<TrendingUp className="h-4 w-4 text-indigo-300" />}>
        <div className="h-64">
          <ResponsiveContainer>
            <LineChart data={chart} margin={{ left: -20, right: 12 }}>
              <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
              <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 12 }} />
              <YAxis domain={[0, 100]} unit="%" tick={{ fill: "#94a3b8", fontSize: 12 }} />
              <Tooltip contentStyle={tooltipStyle} />
              <ReferenceLine y={85} stroke="#34d399" strokeDasharray="4 4" label={{ value: "threshold", fill: "#34d399", fontSize: 11, position: "insideTopRight" }} />
              <Line type="monotone" dataKey="score" stroke="#818cf8" strokeWidth={2.5} dot={{ r: 5, fill: "#818cf8" }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {logs.length === 0 && <Empty title="No optimization iterations were run">The baseline met the threshold or there were no failures to fix.</Empty>}
      {logs.map((l) => (
        <IterationCard key={l.iteration} l={l} />
      ))}
    </div>
  );
}

function IterationCard({ l }: { l: IterationLog }) {
  const Icon = l.outcome === "improved" ? ArrowUpRight : l.outcome === "regressed" ? ArrowDownRight : Minus;
  const tone = l.outcome === "improved" ? "green" : l.outcome === "regressed" ? "red" : "slate";
  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          <GitCommitVertical className="h-4 w-4 text-indigo-300" /> Iteration {l.iteration}
          <span className="text-xs font-normal text-slate-500">
            v{l.definition_version_before} → v{l.definition_version_after}
          </span>
        </span>
      }
      actions={
        <div className="flex items-center gap-2">
          <Chip tone={tone as any}>
            <Icon className="h-3 w-3" /> {l.outcome}
          </Chip>
          <Chip tone={l.kept ? "green" : "amber"}>{l.kept ? "kept" : "reverted"}</Chip>
        </div>
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
        <span className="text-2xl font-semibold text-white">{pct(l.previous_score)}</span>
        <ArrowRight className="h-4 w-4 text-slate-500" />
        <span className="text-2xl font-semibold text-white">{l.new_score == null ? "—" : pct(l.new_score)}</span>
        {l.delta != null && <span className={l.delta > 0 ? "text-emerald-300" : l.delta < 0 ? "text-rose-300" : "text-slate-400"}>({l.delta > 0 ? "+" : ""}{(l.delta * 100).toFixed(1)} pts)</span>}
      </div>
      <div className="grid gap-5 lg:grid-cols-3">
        <div>
          <div className="label">Failures diagnosed ({l.failed_case_ids.length})</div>
          <div className="mb-2 flex flex-wrap gap-1.5">
            {Object.entries(l.failure_categories).map(([k, v]) => (
              <Chip key={k}>
                {FAILURE_LABELS[k] ?? k}: {v}
              </Chip>
            ))}
          </div>
          <ul className="space-y-1 text-xs text-slate-400">
            {l.root_causes.map((r, i) => (
              <li key={i}>• {r}</li>
            ))}
          </ul>
          {(l.newly_passing.length > 0 || l.newly_failing.length > 0) && (
            <div className="mt-3 space-y-1 text-xs">
              {l.newly_passing.length > 0 && <div className="text-emerald-300">Newly passing: {l.newly_passing.join(", ")}</div>}
              {l.newly_failing.length > 0 && <div className="text-rose-300">Newly failing: {l.newly_failing.join(", ")}</div>}
            </div>
          )}
          {l.note && <p className="mt-3 text-xs text-amber-300">{l.note}</p>}
        </div>
        <div className="space-y-3 lg:col-span-2">
          <div className="label">Targeted changes ({l.changes.length})</div>
          {l.changes.map((c, i) => (
            <details key={i} className="rounded-xl border border-white/[0.06] bg-white/[0.02]">
              <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-4 py-3 text-sm">
                <code className="rounded bg-white/10 px-1.5 py-0.5 text-xs text-indigo-200">{c.target}</code>
                <Chip>{FAILURE_LABELS[c.category] ?? c.category}</Chip>
                {typeof c.before !== "string" && (
                  <span className="text-xs text-slate-400">
                    {fmt(c.before)} → <b className="text-white">{fmt(c.after)}</b>
                  </span>
                )}
                <span className="ml-auto text-[11px] text-slate-500">addresses {c.addressed_cases.length} case(s)</span>
              </summary>
              <div className="space-y-2 border-t border-white/[0.06] px-4 py-3 text-xs">
                <p className="text-slate-300">{c.reason}</p>
                {c.rejection_reason && <p className="text-amber-300">LLM patch rejected: {c.rejection_reason}</p>}
                {typeof c.before === "string" && (
                  <div className="grid gap-2 md:grid-cols-2">
                    <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-rose-500/5 p-3 text-rose-100/80">{c.before}</pre>
                    <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-emerald-500/5 p-3 text-emerald-100/90">{fmt(c.after)}</pre>
                  </div>
                )}
                <p className="text-slate-500">Cases: {c.addressed_cases.join(", ")}</p>
              </div>
            </details>
          ))}
        </div>
      </div>
    </Card>
  );
}
