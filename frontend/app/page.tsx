"use client";

import { Activity, ArrowRight, Bot, FlaskConical, Gauge, PlusCircle, RefreshCw } from "lucide-react";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, Empty, ErrorBanner, Loading, PageHeader, StatCard, StatusBadge } from "@/components/ui";
import { usePolling } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { pct, timeAgo } from "@/lib/format";

export default function DashboardPage() {
  const { data, error, loading, reload } = usePolling(() => api.dashboard(), {
    intervalMs: 5000,
    active: (d) => !!d && d.in_progress > 0,
  });

  const chart =
    data?.recent
      .filter((r) => r.metrics?.final_score != null)
      .map((r) => ({ name: (r.agent_name || r.id).slice(0, 18), score: Math.round(r.metrics.final_score * 100), initial: Math.round((r.metrics.initial_score ?? 0) * 100) }))
      .reverse() ?? [];

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        eyebrow="Overview"
        title="The agent that builds agents"
        subtitle="Brief + documents in. A grounded, tested agent and an honest quality report out."
        actions={
          <>
            <button className="btn-ghost" onClick={reload}>
              <RefreshCw className="h-4 w-4" /> Refresh
            </button>
            <Link href="/create" className="btn-primary">
              <PlusCircle className="h-4 w-4" /> Create agent
            </Link>
          </>
        }
      />
      {error && <ErrorBanner message={error} onRetry={reload} />}
      {loading && !data && <Loading />}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard label="Agents generated" value={data.agents_generated} hint={`${data.total_runs} runs · ${data.failed_runs} failed`} icon={<Bot className="h-4 w-4" />} />
            <StatCard label="Evaluation runs" value={data.evaluation_runs} hint="baseline + optimization re-runs" icon={<FlaskConical className="h-4 w-4" />} accent="violet" />
            <StatCard label="Avg. quality" value={pct(data.average_quality)} hint="strict pass rate of completed runs" icon={<Gauge className="h-4 w-4" />} accent="emerald" />
            <StatCard label="Optimization iterations" value={data.total_iterations} hint={`${data.in_progress} run(s) in progress`} icon={<Activity className="h-4 w-4" />} accent="amber" />
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3" title="Recent factory runs" actions={<Link href="/runs" className="text-xs text-indigo-300 hover:underline">View all</Link>}>
              {data.recent.length === 0 ? (
                <Empty title="No runs yet">Create your first agent from a brief and a few documents.</Empty>
              ) : (
                <div className="-mx-2 overflow-x-auto">
                  <table className="table-base">
                    <thead>
                      <tr>
                        <th>Agent</th>
                        <th>Status</th>
                        <th>Score</th>
                        <th>Updated</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {data.recent.map((r) => (
                        <tr key={r.id} className="hover:bg-white/[0.02]">
                          <td>
                            <div className="font-medium text-white">{r.agent_name || "Untitled agent"}</div>
                            <div className="line-clamp-1 max-w-xs text-xs text-slate-500">{r.brief}</div>
                          </td>
                          <td>
                            <StatusBadge status={r.status} />
                            {r.source === "demo" && <span className="ml-2 text-[10px] uppercase tracking-wider text-violet-300">demo</span>}
                          </td>
                          <td className="font-medium">{pct(r.metrics?.final_score)}</td>
                          <td className="text-xs text-slate-400">{timeAgo(r.updated_at)}</td>
                          <td>
                            <Link href={`/runs/${r.id}`} className="text-indigo-300 hover:text-indigo-200">
                              <ArrowRight className="h-4 w-4" />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card className="lg:col-span-2" title="Quality: initial vs final">
              {chart.length === 0 ? (
                <Empty title="No completed runs">Scores appear once a run finishes evaluation.</Empty>
              ) : (
                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chart} margin={{ left: -20, right: 8 }}>
                      <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
                      <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} interval={0} />
                      <YAxis domain={[0, 100]} tick={{ fill: "#94a3b8", fontSize: 11 }} unit="%" />
                      <Tooltip contentStyle={{ background: "#0a1020", border: "1px solid rgba(255,255,255,.1)", borderRadius: 12 }} cursor={{ fill: "rgba(255,255,255,.03)" }} />
                      <Bar dataKey="initial" name="Initial" fill="#475569" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="score" name="Final" radius={[6, 6, 0, 0]}>
                        {chart.map((c, i) => (
                          <Cell key={i} fill={c.score >= 85 ? "#34d399" : "#818cf8"} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <Card className="mt-6" title="How ForgeAI works">
            <ol className="grid gap-3 text-sm text-slate-300 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Interview", "Reads the brief and documents, asks ≤5 clarifying questions, writes requirements."],
                ["Guard", "Checks every requirement against verifiable document evidence; flags what can't be grounded."],
                ["Forge", "Generates the agent: prompt sections, retrieval config, only the tools the brief needs."],
                ["Prove", "Generates ≥20 validated test cases, judges them, fixes failures for ≤3 iterations, reports honestly."],
              ].map(([t, d], i) => (
                <li key={t} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-4">
                  <div className="text-xs text-indigo-300">Step {i + 1}</div>
                  <div className="mt-1 font-medium text-white">{t}</div>
                  <div className="mt-1 text-slate-400">{d}</div>
                </li>
              ))}
            </ol>
          </Card>
        </>
      )}
    </div>
  );
}
