"use client";

import { Bot, MessagesSquare, Wrench } from "lucide-react";
import Link from "next/link";
import { Chip, Empty, ErrorBanner, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";

export default function PlaygroundIndex() {
  const { data, error, loading, reload } = useApi(() => api.agents());
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Generic chat runner" title="Agent playground" subtitle="Every agent is loaded from its agent_definition.json by the same runtime — no per-agent code." />
      {error && <ErrorBanner message={error} onRetry={reload} />}
      {loading && !data && <Loading />}
      {data && data.length === 0 && (
        <Empty icon={<Bot className="h-6 w-6" />} title="No generated agents yet">
          Run the factory to generate an agent, then chat with it here.
        </Empty>
      )}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {data?.map((a) => (
          <Link key={a.agent_id} href={`/playground/${a.agent_id}`} className="card group p-5 transition hover:border-indigo-400/30 hover:shadow-glow">
            <div className="flex items-start justify-between gap-3">
              <span className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-blue-500/30 to-violet-500/30">
                <Bot className="h-5 w-5 text-indigo-200" />
              </span>
              <div className="flex gap-1.5">
                {a.source === "demo" && <Chip tone="violet">demo</Chip>}
                <Chip tone={a.final_score != null && a.final_score >= 0.85 ? "green" : "blue"}>{pct(a.final_score)}</Chip>
              </div>
            </div>
            <div className="mt-4 font-semibold text-white">{a.name}</div>
            <p className="mt-1 line-clamp-3 text-sm text-slate-400">{a.description}</p>
            <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Wrench className="h-3.5 w-3.5" /> {a.tools.length ? a.tools.join(", ") : "no tools"} · v{a.version} · {a.documents.length} docs
            </div>
            <div className="mt-4 flex items-center gap-1.5 text-sm text-indigo-300 group-hover:text-indigo-200">
              <MessagesSquare className="h-4 w-4" /> Open chat
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
