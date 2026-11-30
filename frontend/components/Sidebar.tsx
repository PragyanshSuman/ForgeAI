"use client";

import clsx from "clsx";
import { Bot, Boxes, Hammer, LayoutDashboard, Menu, MessagesSquare, PlusCircle, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, API_URL } from "@/lib/api";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/create", label: "Create agent", icon: PlusCircle },
  { href: "/runs", label: "Factory runs", icon: Boxes },
  { href: "/playground", label: "Agent playground", icon: MessagesSquare },
];

export default function Sidebar() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<{ ok: boolean; label: string } | null>(null);

  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    api
      .health(true)
      .then((h) =>
        setHealth({
          ok: !!h.llm_ready,
          label: h.llm_ready ? `${h.llm_provider} · ${h.llm_model}` : h.llm?.generator?.hint || "LLM not ready",
        }),
      )
      .catch(() => setHealth({ ok: false, label: `API offline (${API_URL})` }));
  }, []);

  const nav = (
    <nav className="flex h-full flex-col">
      <Link href="/" className="flex items-center gap-3 px-2 py-1">
        <span className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-glow">
          <Hammer className="h-5 w-5 text-white" />
        </span>
        <span>
          <span className="block text-lg font-semibold tracking-tight text-white">ForgeAI</span>
          <span className="block text-[11px] uppercase tracking-[0.18em] text-slate-500">Agent factory</span>
        </span>
      </Link>
      <div className="mt-8 space-y-1">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={clsx(
                "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition",
                active ? "bg-white/[0.07] text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.06)]" : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200",
              )}
            >
              <Icon className={clsx("h-4 w-4", active && "text-indigo-300")} />
              {label}
            </Link>
          );
        })}
      </div>
      <div className="mt-auto rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <Bot className="h-3.5 w-3.5" /> Model backend
        </div>
        <div className="mt-1.5 flex items-start gap-2 text-xs">
          <span
            className={clsx(
              "mt-1 h-2 w-2 shrink-0 rounded-full",
              health === null ? "bg-slate-500" : health.ok ? "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,.8)]" : "bg-rose-400",
            )}
          />
          <span className="break-words text-slate-300">{health?.label ?? "checking…"}</span>
        </div>
      </div>
    </nav>
  );

  return (
    <>
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-white/[0.06] bg-ink-950/60 px-4 py-6 backdrop-blur lg:block">
        {nav}
      </aside>
      <div className="fixed inset-x-0 top-0 z-40 flex items-center justify-between border-b border-white/[0.06] bg-ink-950/90 px-4 py-3 backdrop-blur lg:hidden">
        <Link href="/" className="flex items-center gap-2 font-semibold text-white">
          <Hammer className="h-5 w-5 text-indigo-300" /> ForgeAI
        </Link>
        <button aria-label="Open menu" className="btn-ghost px-2.5 py-2" onClick={() => setOpen(true)}>
          <Menu className="h-5 w-5" />
        </button>
      </div>
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 border-r border-white/10 bg-ink-950 px-4 py-6">
            <button aria-label="Close menu" className="absolute right-3 top-3 p-2 text-slate-400" onClick={() => setOpen(false)}>
              <X className="h-5 w-5" />
            </button>
            {nav}
          </div>
        </div>
      )}
    </>
  );
}
