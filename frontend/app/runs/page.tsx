"use client";

import { ArrowRight, Boxes, PlusCircle, Trash2 } from "lucide-react";
import Link from "next/link";
import { Card, Empty, ErrorBanner, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { usePolling } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { pct, timeAgo } from "@/lib/format";

export default function RunsPage() {
  const { data, error, loading, reload } = usePolling(() => api.runs(), {
    intervalMs: 4000,
    active: (d) => !!d?.some((r) => ["queued", "running"].includes(r.status)),
  });

  const remove = async (id: string) => {
    if (!confirm(`Delete run ${id} and all its artifacts? This cannot be undone.`)) return;
    try {
      await api.deleteRun(id);
      reload();
    } catch (e: any) {
      alert(e.message);
    }
  };

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        eyebrow="Factory"
        title="Factory runs"
        subtitle="Every run keeps its requirements, agent versions, eval set, iteration log and report."
        actions={
          <Link href="/create" className="btn-primary">
            <PlusCircle className="h-4 w-4" /> New run
          </Link>
        }
      />
      {error && <ErrorBanner message={error} onRetry={reload} />}
      {loading && !data && <Loading />}
      {data && data.length === 0 && <Empty icon={<Boxes className="h-6 w-6" />} title="No runs yet" />}
      {data && data.length > 0 && (
        <Card>
          <div className="-mx-2 overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Status</th>
                  <th>Stage</th>
                  <th>Initial → final</th>
                  <th>Iterations</th>
                  <th>Created</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id} className="hover:bg-white/[0.02]">
                    <td>
                      <Link href={`/runs/${r.id}`} className="font-medium text-white hover:text-indigo-200">
                        {r.agent_name || "Untitled agent"}
                      </Link>
                      <div className="text-xs text-slate-500">
                        {r.id} {r.source === "demo" && <span className="ml-1 text-violet-300">· committed demo</span>}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={r.status} />
                    </td>
                    <td className="text-xs text-slate-400">{r.stages.find((s) => s.key === r.current_stage)?.label ?? "—"}</td>
                    <td className="whitespace-nowrap">
                      {pct(r.metrics?.initial_score)} → <span className="font-medium text-white">{pct(r.metrics?.final_score)}</span>
                    </td>
                    <td>{r.metrics?.iterations ?? "—"}</td>
                    <td className="whitespace-nowrap text-xs text-slate-400">{timeAgo(r.created_at)}</td>
                    <td className="whitespace-nowrap text-right">
                      {r.source !== "demo" && !["running", "queued"].includes(r.status) && (
                        <button aria-label="Delete run" className="mr-3 text-slate-500 hover:text-rose-300" onClick={() => remove(r.id)}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                      <Link href={`/runs/${r.id}`} className="inline-block text-indigo-300">
                        <ArrowRight className="h-4 w-4" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
