"use client";

import clsx from "clsx";
import { ArrowLeft, Ban, Bot, FileText, Loader2, RotateCcw, Send, User, Wrench } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Chip, ErrorBanner, Loading } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { ChatTurn } from "@/types";

export default function ChatPage() {
  const { agentId } = useParams<{ agentId: string }>();
  const { data: def, error } = useApi(() => api.agentDefinition(agentId), [agentId]);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const storeKey = `forgeai-chat-${agentId}`;

  useEffect(() => {
    try {
      const saved = sessionStorage.getItem(storeKey);
      if (saved) setTurns(JSON.parse(saved));
    } catch {
      /* storage unavailable: start fresh */
    }
  }, [storeKey]);
  useEffect(() => {
    try {
      sessionStorage.setItem(storeKey, JSON.stringify(turns.slice(-40)));
    } catch {
      /* ignore */
    }
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, storeKey]);

  const send = async (text?: string) => {
    const q = (text ?? input).trim();
    if (!q || busy) return;
    setInput("");
    const history = turns.filter((t) => !t.error).map((t) => ({ role: t.role, content: t.content }));
    setTurns((t) => [...t, { role: "user", content: q }]);
    setBusy(true);
    try {
      const r = await api.chat(agentId, q, history);
      setTurns((t) => [...t, { role: "assistant", content: r.answer, response: r }]);
    } catch (e: any) {
      setTurns((t) => [...t, { role: "assistant", content: "", error: e.message }]);
    } finally {
      setBusy(false);
    }
  };

  if (error) return <ErrorBanner message={error} />;
  if (!def) return <Loading />;
  const suggestions = def.in_scope_topics.slice(0, 3).map((t) => `What does the policy say about ${t.toLowerCase()}?`);

  return (
    <div className="mx-auto flex h-[calc(100vh-7rem)] max-w-4xl flex-col lg:h-[calc(100vh-4rem)]">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <Link href="/playground" aria-label="Back" className="btn-ghost px-2.5 py-2">
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="min-w-0">
            <h1 className="truncate text-lg font-semibold text-white">{def.name}</h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              v{def.version} · {def.documents.length} documents ·
              {def.tools.length ? def.tools.map((t) => <Chip key={t.name} tone="blue">{t.name}</Chip>) : " no tools"}
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <Link href={`/runs/${agentId}`} className="btn-ghost px-3 py-2 text-xs">
            Run details
          </Link>
          <button className="btn-ghost px-3 py-2 text-xs" onClick={() => setTurns([])}>
            <RotateCcw className="h-3.5 w-3.5" /> Clear
          </button>
        </div>
      </div>

      <div className="card flex-1 overflow-y-auto p-4 sm:p-6">
        {turns.length === 0 && (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <Bot className="h-10 w-10 text-indigo-300" />
            <p className="mt-3 max-w-md text-sm text-slate-400">{def.description}</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {suggestions.map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-xl border border-white/10 px-3 py-2 text-left text-xs text-slate-300 hover:bg-white/[0.04]">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="space-y-5">
          {turns.map((t, i) => (
            <div key={i} className={clsx("flex gap-3", t.role === "user" && "flex-row-reverse")}>
              <span className={clsx("grid h-8 w-8 shrink-0 place-items-center rounded-lg", t.role === "user" ? "bg-blue-500/20" : "bg-violet-500/20")}>
                {t.role === "user" ? <User className="h-4 w-4 text-blue-200" /> : <Bot className="h-4 w-4 text-violet-200" />}
              </span>
              <div className={clsx("max-w-[85%] rounded-2xl px-4 py-3 text-sm", t.role === "user" ? "bg-blue-600/20 text-slate-100" : "border border-white/[0.06] bg-white/[0.03]")}>
                {t.error ? (
                  <span className="text-rose-300">{t.error}</span>
                ) : (
                  <>
                    {t.response?.refused && (
                      <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-amber-300">
                        <Ban className="h-3.5 w-3.5" /> Refused{t.response.refusal_reason ? ` — ${t.response.refusal_reason}` : ""}
                      </div>
                    )}
                    <p className="whitespace-pre-wrap leading-relaxed text-slate-200">{t.content}</p>
                    {t.response && t.response.citations.length > 0 && (
                      <div className="mt-3 border-t border-white/[0.06] pt-2">
                        <div className="mb-1 text-[11px] uppercase tracking-wider text-slate-500">Sources</div>
                        <div className="flex flex-wrap gap-1.5">
                          {t.response.citations.map((c) => (
                            <span key={c.chunk_id} title={t.response?.retrieved.find((r) => r.chunk_id === c.chunk_id)?.text} className="chip border-white/10 bg-white/[0.04] text-slate-300">
                              <FileText className="h-3 w-3" /> {c.source} · {c.chunk_id}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                    {t.response && t.response.tool_calls.length > 0 && (
                      <div className="mt-2 space-y-1 text-[11px] text-slate-400">
                        {t.response.tool_calls.map((tc, j) => (
                          <div key={j} className="flex items-start gap-1.5">
                            <Wrench className="mt-0.5 h-3 w-3" /> {tc.name}({JSON.stringify(tc.arguments)}) → {tc.ok ? "ok" : tc.error}
                          </div>
                        ))}
                      </div>
                    )}
                    {t.response && t.response.warnings.length > 0 && <div className="mt-2 text-[11px] text-amber-300/80">{t.response.warnings.join(" · ")}</div>}
                    {t.response && <div className="mt-1.5 text-[10px] text-slate-600">{t.response.latency_seconds}s</div>}
                  </>
                )}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex items-center gap-2 text-sm text-slate-400">
              <Loader2 className="h-4 w-4 animate-spin" /> Retrieving and answering… (local CPU models can take 30–90 s)
            </div>
          )}
          <div ref={end} />
        </div>
      </div>

      <form
        className="mt-4 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input className="input flex-1" placeholder="Ask the agent a question…" value={input} maxLength={2000} onChange={(e) => setInput(e.target.value)} disabled={busy} />
        <button className="btn-primary" disabled={busy || !input.trim()} aria-label="Send">
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}
