"use client";

import clsx from "clsx";
import { Activity, BarChart3, ClipboardList, FileArchive, MessagesSquare, TrendingUp } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { StatusBadge } from "@/components/ui";
import { useRun } from "@/hooks/useRun";

const TABS = [
  { seg: "", label: "Execution", icon: Activity },
  { seg: "/requirements", label: "Intake & requirements", icon: ClipboardList },
  { seg: "/evaluation", label: "Evaluation", icon: BarChart3 },
  { seg: "/optimization", label: "Optimization", icon: TrendingUp },
  { seg: "/reports", label: "Reports & artifacts", icon: FileArchive },
];

/** Shared header + tab bar for all run pages. */
export default function RunShell({ id, children }: { id: string; children: ReactNode }) {
  const path = usePathname();
  const { data: run } = useRun(id);
  const base = `/runs/${id}`;
  return (
    <div>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase tracking-[0.16em] text-indigo-300/80">Factory run · {id}</div>
          <h1 className="mt-1 truncate text-2xl font-semibold tracking-tight text-white sm:text-3xl">{run?.agent_name || "New agent"}</h1>
          {run && <p className="mt-1 line-clamp-2 max-w-3xl text-sm text-slate-400">{run.brief}</p>}
        </div>
        <div className="flex items-center gap-2">
          {run && <StatusBadge status={run.status} />}
          {run?.status === "completed" && (
            <Link href={`/playground/${id}`} className="btn-primary px-3 py-2">
              <MessagesSquare className="h-4 w-4" /> Chat with agent
            </Link>
          )}
        </div>
      </div>
      <div className="-mx-1 mb-6 flex gap-1 overflow-x-auto border-b border-white/[0.06] px-1">
        {TABS.map(({ seg, label, icon: Icon }) => {
          const href = base + seg;
          const active = seg === "" ? path === base : path.startsWith(href);
          return (
            <Link
              key={seg}
              href={href}
              className={clsx(
                "-mb-px flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm transition",
                active ? "border-indigo-400 text-white" : "border-transparent text-slate-400 hover:text-slate-200",
              )}
            >
              <Icon className="h-4 w-4" /> {label}
            </Link>
          );
        })}
      </div>
      {children}
    </div>
  );
}
