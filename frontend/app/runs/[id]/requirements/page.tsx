"use client";

import clsx from "clsx";
import { CheckCircle2, ClipboardCheck, HelpCircle, Loader2, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import Markdown from "@/components/Markdown";
import { Card, Chip, Empty, ErrorBanner, KV, List, Loading } from "@/components/ui";
import { usePolling } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { GroundabilityItem, Requirements } from "@/types";

const LIVE = ["queued", "running"];

export default function RequirementsPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, reload } = usePolling(() => api.requirements(id), { intervalMs: 3000, active: (d) => !d || LIVE.includes(d.status) }, [id]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Partial<Requirements>>({});

  useEffect(() => {
    if (data?.requirements) setDraft(data.requirements);
  }, [data?.requirements]);

  if (error && !data) return <ErrorBanner message={error} onRetry={reload} />;
  if (!data) return <Loading />;
  const a = data.intake_analysis;
  const req = data.requirements;
  const g = data.groundability;

  const sendAnswers = async () => {
    setBusy(true);
    setActionError(null);
    try {
      await api.clarify(id, (a?.questions ?? []).map((q) => ({ question: q.question, answer: answers[q.question] ?? "" })));
      await reload();
    } catch (e: any) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const approve = async (ok: boolean) => {
    setBusy(true);
    setActionError(null);
    try {
      const listFields = ["supported_topics", "must_answer_topics", "must_refuse_topics", "assumptions", "acceptance_criteria"] as const;
      const edits: Record<string, unknown> | undefined = editing
        ? {
            ...Object.fromEntries(["agent_name", "purpose", "scope", "target_audience", "tone"].map((k) => [k, (draft as any)[k]])),
            ...Object.fromEntries(listFields.map((k) => [k, (draft as any)[k]])),
          }
        : undefined;
      await api.approve(id, ok, edits);
      await reload();
    } catch (e: any) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {actionError && <ErrorBanner message={actionError} />}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1" title="Parsed brief" icon={<ClipboardCheck className="h-4 w-4 text-indigo-300" />}>
          <blockquote className="mb-4 border-l-2 border-indigo-400/50 pl-3 text-sm italic text-slate-300">{data.brief}</blockquote>
          {a ? (
            <>
              <KV k="Agent" v={a.agent_name} />
              <KV k="Audience" v={a.audience} />
              <KV k="Tone" v={a.tone} />
              <div className="mt-4">
                <div className="label">Requested capabilities</div>
                <List items={a.requested_capabilities} />
              </div>
              {a.missing_information.length > 0 && (
                <div className="mt-4">
                  <div className="label">Missing information</div>
                  <List items={a.missing_information} />
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-slate-500">The intake interviewer has not run yet.</p>
          )}
        </Card>

        <Card className="lg:col-span-2" title="Clarifying questions" icon={<HelpCircle className="h-4 w-4 text-indigo-300" />} actions={a && <Chip>{a.questions.length} / 5 max</Chip>}>
          {!a && <Empty title="Waiting for the interviewer" />}
          {a && a.questions.length === 0 && <p className="text-sm text-slate-400">The brief and documents were clear enough — no questions were needed.</p>}
          {a && a.questions.length > 0 && data.status === "awaiting_clarification" && (
            <div className="space-y-4">
              {a.questions.map((q, i) => (
                <div key={i}>
                  <label className="block text-sm font-medium text-slate-100">
                    {i + 1}. {q.question}
                  </label>
                  {q.why && <p className="mb-2 mt-0.5 text-xs text-slate-500">Why: {q.why}</p>}
                  <textarea
                    className="input min-h-[64px]"
                    placeholder={`Suggested: ${q.suggested_answer || "no preference"} (leave blank to accept)`}
                    value={answers[q.question] ?? ""}
                    onChange={(e) => setAnswers({ ...answers, [q.question]: e.target.value })}
                  />
                </div>
              ))}
              <div className="flex justify-end">
                <button className="btn-primary" disabled={busy} onClick={sendAnswers}>
                  {busy && <Loader2 className="h-4 w-4 animate-spin" />} Submit answers
                </button>
              </div>
            </div>
          )}
          {a && a.questions.length > 0 && data.status !== "awaiting_clarification" && (
            <ul className="space-y-3">
              {(req?.clarifications ?? a.questions.map((q) => ({ question: q.question, answer: "(pending)", answered_by: "default", why: q.why }))).map((c, i) => (
                <li key={i} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3 text-sm">
                  <div className="font-medium text-slate-100">{c.question}</div>
                  <div className="mt-1 text-slate-300">{c.answer}</div>
                  <div className="mt-1">
                    <Chip tone={c.answered_by === "requester" ? "blue" : "slate"}>{c.answered_by === "requester" ? "answered by requester" : "interviewer default"}</Chip>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {g && <GroundabilityCard g={g} />}

      {req && (
        <Card
          title="Requirements document"
          actions={
            <div className="flex items-center gap-2">
              {req.approved ? <Chip tone="green">approved ({req.approved_by})</Chip> : <Chip tone="amber">not approved</Chip>}
              {data.status === "awaiting_approval" && (
                <button className="btn-ghost px-3 py-1.5 text-xs" onClick={() => setEditing(!editing)}>
                  {editing ? "Preview" : "Edit"}
                </button>
              )}
            </div>
          }
        >
          {editing ? (
            <RequirementsEditor draft={draft} setDraft={setDraft} />
          ) : (
            <div className="grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <KV k="Agent name" v={req.agent_name} />
                <KV k="Audience" v={req.target_audience} />
                <KV k="Tone" v={req.tone} />
                <div>
                  <div className="label">Purpose</div>
                  <p className="text-sm text-slate-300">{req.purpose}</p>
                </div>
                <div>
                  <div className="label">Scope</div>
                  <p className="text-sm text-slate-300">{req.scope}</p>
                </div>
                <div>
                  <div className="label">Acceptance criteria</div>
                  <List items={req.acceptance_criteria} />
                </div>
              </div>
              <div className="space-y-4">
                <div>
                  <div className="label text-emerald-300/80">Must answer</div>
                  <List items={req.must_answer_topics} />
                </div>
                <div>
                  <div className="label text-rose-300/80">Must refuse</div>
                  <List items={req.must_refuse_topics} />
                </div>
                <div>
                  <div className="label">Supported topics</div>
                  <div className="flex flex-wrap gap-1.5">
                    {req.supported_topics.map((t) => (
                      <Chip key={t}>{t}</Chip>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="label">Assumptions</div>
                  <List items={req.assumptions} />
                </div>
              </div>
            </div>
          )}
          {data.status === "awaiting_approval" && (
            <div className="mt-6 flex flex-wrap justify-end gap-2 border-t border-white/[0.06] pt-4">
              <button className="btn-danger" disabled={busy} onClick={() => approve(false)}>
                <XCircle className="h-4 w-4" /> Reject
              </button>
              <button className="btn-primary" disabled={busy} onClick={() => approve(true)}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />} Approve {editing && "with edits"} & build agent
              </button>
            </div>
          )}
        </Card>
      )}

      {data.requirements_md && (
        <Card title="requirements.md">
          <Markdown>{data.requirements_md}</Markdown>
        </Card>
      )}
    </div>
  );
}

function GroundabilityCard({ g }: { g: NonNullable<ReturnType<typeof Object>> & any }) {
  return (
    <Card title="Groundability guard" icon={g.unsupported ? <ShieldAlert className="h-4 w-4 text-amber-300" /> : <ShieldCheck className="h-4 w-4 text-emerald-300" />}>
      <div className="mb-4 flex flex-wrap gap-2">
        <Chip tone="green">{g.supported} supported</Chip>
        <Chip tone="amber">{g.partial} partial</Chip>
        <Chip tone="red">{g.unsupported} unsupported</Chip>
        {g.blocking && <Chip tone="red">blocking</Chip>}
      </div>
      <p className="mb-4 text-sm text-slate-400">{g.summary}</p>
      <div className="space-y-2">
        {g.items.map((it: GroundabilityItem, i: number) => (
          <details key={i} className="group rounded-xl border border-white/[0.06] bg-white/[0.02]">
            <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 text-sm">
              <span className={clsx("h-2 w-2 shrink-0 rounded-full", it.status === "supported" ? "bg-emerald-400" : it.status === "partial" ? "bg-amber-400" : "bg-rose-400")} />
              <span className="flex-1 text-slate-100">{it.requirement}</span>
              <Chip tone={it.status === "supported" ? "green" : it.status === "partial" ? "amber" : "red"}>{it.status}</Chip>
            </summary>
            <div className="space-y-2 border-t border-white/[0.06] px-4 py-3 text-sm">
              <p className="text-slate-300">{it.rationale}</p>
              {it.status_overridden && <p className="text-amber-300">Deterministic override: {it.status_overridden}</p>}
              {it.satisfied_by_tool && <p className="text-blue-300">Satisfied by tool: {it.satisfied_by_tool}</p>}
              <p className="text-xs text-slate-500">
                Verified quotes: {it.verified_quotes} · unverified (rejected): {it.unverified_quotes}
              </p>
              {it.evidence.map((e, j) => (
                <blockquote key={j} className="border-l-2 border-white/10 pl-3 text-xs text-slate-400">
                  “{e.quote}” — <span className="text-slate-500">{e.source}</span>
                </blockquote>
              ))}
              {it.recommendation && it.status !== "supported" && <p className="text-slate-300">Recommendation: {it.recommendation}</p>}
            </div>
          </details>
        ))}
      </div>
      {Object.keys(g.injection_warnings || {}).length > 0 && (
        <div className="mt-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          Prompt-injection-like text detected (treated strictly as data):{" "}
          {Object.entries(g.injection_warnings).map(([doc, hits]: any) => (
            <div key={doc} className="mt-1">
              <b>{doc}</b>: “{hits[0]}”
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function RequirementsEditor({ draft, setDraft }: { draft: Partial<Requirements>; setDraft: (d: Partial<Requirements>) => void }) {
  const text = (k: keyof Requirements, label: string, area = false) => (
    <div>
      <label className="label">{label}</label>
      {area ? (
        <textarea className="input min-h-[80px]" value={(draft[k] as string) ?? ""} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
      ) : (
        <input className="input" value={(draft[k] as string) ?? ""} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
      )}
    </div>
  );
  const list = (k: keyof Requirements, label: string) => (
    <div>
      <label className="label">{label} (one per line)</label>
      <textarea
        className="input min-h-[110px] font-mono text-xs"
        value={((draft[k] as string[]) ?? []).join("\n")}
        onChange={(e) => setDraft({ ...draft, [k]: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) })}
      />
    </div>
  );
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {text("agent_name", "Agent name")}
      {text("target_audience", "Audience")}
      {text("tone", "Tone")}
      {text("purpose", "Purpose")}
      <div className="md:col-span-2">{text("scope", "Scope", true)}</div>
      {list("must_answer_topics", "Must-answer topics")}
      {list("must_refuse_topics", "Must-refuse topics")}
      {list("supported_topics", "Supported topics")}
      {list("acceptance_criteria", "Acceptance criteria")}
    </div>
  );
}
