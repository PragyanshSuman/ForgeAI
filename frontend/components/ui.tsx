"use client";

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleDashed, Clock, Loader2, PauseCircle, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { pct, STATUS_LABELS } from "@/lib/format";

export function PageHeader({ title, subtitle, actions, eyebrow }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-xs font-medium uppercase tracking-[0.16em] text-indigo-300/80">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-3xl text-sm text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ children, className, title, icon, actions }: { children: ReactNode; className?: string; title?: ReactNode; icon?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={clsx("card card-pad", className)}>
      {(title || actions) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            {icon}
            {title}
          </h2>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatCard({ label, value, hint, icon, accent = "blue" }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; accent?: "blue" | "violet" | "emerald" | "amber" }) {
  const ring = { blue: "from-blue-500/20", violet: "from-violet-500/20", emerald: "from-emerald-500/20", amber: "from-amber-500/20" }[accent];
  return (
    <div className="card relative overflow-hidden p-5">
      <div className={clsx("pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-gradient-to-br to-transparent blur-2xl", ring)} />
      <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
        {label}
        <span className="text-slate-500">{icon}</span>
      </div>
      <div className="mt-3 text-3xl font-semibold tracking-tight text-white">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

const STATUS_STYLE: Record<string, string> = {
  completed: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  failed: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  running: "border-blue-500/30 bg-blue-500/10 text-blue-300",
  queued: "border-blue-500/30 bg-blue-500/10 text-blue-300",
  awaiting_clarification: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  awaiting_approval: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  created: "border-slate-500/30 bg-slate-500/10 text-slate-300",
};

export function StatusBadge({ status }: { status: string }) {
  const Icon =
    status === "completed" ? CheckCircle2 : status === "failed" ? XCircle : status === "running" || status === "queued" ? Loader2 : status.startsWith("awaiting") ? PauseCircle : CircleDashed;
  return (
    <span className={clsx("chip", STATUS_STYLE[status] || STATUS_STYLE.created)}>
      <Icon className={clsx("h-3 w-3", (status === "running" || status === "queued") && "animate-spin")} />
      {STATUS_LABELS[status] || status}
    </span>
  );
}

export function Chip({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "green" | "red" | "amber" | "blue" | "violet" }) {
  const t = {
    slate: "border-white/10 bg-white/[0.04] text-slate-300",
    green: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    red: "border-rose-500/30 bg-rose-500/10 text-rose-300",
    amber: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    blue: "border-blue-500/30 bg-blue-500/10 text-blue-300",
    violet: "border-violet-500/30 bg-violet-500/10 text-violet-300",
  }[tone];
  return <span className={clsx("chip", t)}>{children}</span>;
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1 break-words">{message}</div>
      {onRetry && (
        <button className="text-xs font-medium text-rose-100 underline" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-10 text-sm text-slate-400">
      <Loader2 className="h-4 w-4 animate-spin" /> {label}
    </div>
  );
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 px-6 py-14 text-center">
      <div className="mb-3 text-slate-500">{icon ?? <Clock className="h-6 w-6" />}</div>
      <div className="font-medium text-slate-200">{title}</div>
      {children && <div className="mt-1 max-w-md text-sm text-slate-400">{children}</div>}
    </div>
  );
}

export function ScoreRing({ value, size = 120, label }: { value: number | null | undefined; size?: number; label?: string }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  const r = size / 2 - 9;
  const c = 2 * Math.PI * r;
  const color = value == null ? "#475569" : v >= 0.85 ? "#34d399" : v >= 0.6 ? "#818cf8" : "#fb7185";
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,.07)" strokeWidth={9} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={9} fill="none" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v)} style={{ transition: "stroke-dashoffset .8s ease" }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="text-2xl font-semibold text-white">{pct(value)}</div>
          {label && <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>}
        </div>
      </div>
    </div>
  );
}

export function MetricBar({ label, value }: { label: string; value: number | null | undefined }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="text-slate-400">{label}</span>
        <span className="font-medium text-slate-200">{pct(value)}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
        <div className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all" style={{ width: `${v * 100}%` }} />
      </div>
    </div>
  );
}

export function StageIcon({ status }: { status: string }) {
  if (status === "completed") return <CheckCircle2 className="h-5 w-5 text-emerald-400" />;
  if (status === "failed") return <XCircle className="h-5 w-5 text-rose-400" />;
  if (status === "running") return <Loader2 className="h-5 w-5 animate-spin text-blue-400" />;
  if (status === "waiting") return <PauseCircle className="h-5 w-5 text-amber-400" />;
  return <CircleDashed className="h-5 w-5 text-slate-600" />;
}

export function KV({ k, v }: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-white/[0.04] py-2 text-sm last:border-0">
      <span className="text-slate-400">{k}</span>
      <span className="text-right text-slate-200">{v}</span>
    </div>
  );
}

export function List({ items, empty = "None" }: { items: string[] | undefined; empty?: string }) {
  if (!items?.length) return <p className="text-sm text-slate-500">{empty}</p>;
  return (
    <ul className="space-y-1.5 text-sm text-slate-300">
      {items.map((i, n) => (
        <li key={n} className="flex gap-2">
          <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-indigo-400" />
          <span>{i}</span>
        </li>
      ))}
    </ul>
  );
}
