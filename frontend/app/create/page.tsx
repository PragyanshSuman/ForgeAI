"use client";

import clsx from "clsx";
import { FileArchive, FileSpreadsheet, FileText, Hammer, Loader2, UploadCloud, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Card, ErrorBanner, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes } from "@/lib/format";

const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.zip";
const EXAMPLES = [
  "Create an AI assistant that answers employee questions about company HR policies, including leave, attendance, holidays, and employee benefits. It should provide clear answers and cite the source documents.",
  "Create an AI assistant that helps procurement staff search a ship spare-parts catalogue, understand product specifications, check supplier information, and identify relevant procurement details.",
];

function iconFor(name: string) {
  if (name.endsWith(".zip")) return <FileArchive className="h-4 w-4 text-amber-300" />;
  if (name.endsWith(".csv")) return <FileSpreadsheet className="h-4 w-4 text-emerald-300" />;
  return <FileText className="h-4 w-4 text-blue-300" />;
}

export default function CreatePage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [brief, setBrief] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [unattended, setUnattended] = useState(false);
  const [approval, setApproval] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    const next = [...files];
    for (const f of Array.from(list)) {
      const ext = "." + f.name.split(".").pop()?.toLowerCase();
      if (!ACCEPT.split(",").includes(ext)) {
        setError(`${f.name}: unsupported type. Use PDF, DOCX, TXT, MD, CSV or ZIP.`);
        continue;
      }
      if (!next.some((x) => x.name === f.name)) next.push(f);
    }
    setFiles(next);
  };

  const submit = async () => {
    setError(null);
    if (brief.trim().split(/\s+/).length < 5) return setError("Write at least one sentence describing the assistant.");
    if (!files.length) return setError("Add at least one document.");
    try {
      setBusy("Creating run…");
      const run = await api.createRun({ brief, auto_answer: unattended, require_approval: !unattended && approval, auto_approve: unattended });
      setBusy("Uploading documents…");
      const up = await api.upload(run.id, files);
      if (up.rejected.length) setError(`Some files were rejected: ${up.rejected.map((r) => `${r.filename} (${r.reason})`).join("; ")}`);
      setBusy("Starting the factory…");
      await api.start(run.id);
      router.push(`/runs/${run.id}`);
    } catch (e: any) {
      setError(e.message);
      setBusy(null);
    }
  };

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader eyebrow="New factory run" title="Create an agent" subtitle="Describe the assistant in one paragraph and give ForgeAI the documents it must answer from." />
      <div className="space-y-6">
        <Card title="1 · The brief">
          <textarea
            className="input min-h-[140px] resize-y leading-relaxed"
            placeholder="e.g. I need an assistant that answers HR policy questions for shore staff…"
            value={brief}
            maxLength={4000}
            onChange={(e) => setBrief(e.target.value)}
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <div className="flex flex-wrap gap-2">
              Try:
              {EXAMPLES.map((ex, i) => (
                <button key={i} className="text-indigo-300 hover:underline" onClick={() => setBrief(ex)}>
                  {i === 0 ? "HR policy assistant" : "Ship-spares procurement"}
                </button>
              ))}
            </div>
            <span>{brief.length}/4000</span>
          </div>
        </Card>

        <Card title="2 · Documents">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              addFiles(e.dataTransfer.files);
            }}
            onClick={() => input.current?.click()}
            className={clsx(
              "flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition",
              drag ? "border-indigo-400 bg-indigo-500/10" : "border-white/10 hover:border-white/20 hover:bg-white/[0.02]",
            )}
          >
            <UploadCloud className="h-8 w-8 text-indigo-300" />
            <div className="mt-2 font-medium text-slate-200">Drop files or a ZIP here, or click to browse</div>
            <div className="mt-1 text-xs text-slate-500">PDF, DOCX, TXT, MD, CSV, ZIP · up to 25 MB each</div>
            <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => addFiles(e.target.files)} />
          </div>
          {files.length > 0 && (
            <ul className="mt-4 divide-y divide-white/[0.05] rounded-xl border border-white/[0.06]">
              {files.map((f) => (
                <li key={f.name} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                  {iconFor(f.name.toLowerCase())}
                  <span className="flex-1 truncate text-slate-200">{f.name}</span>
                  <span className="text-xs text-slate-500">{bytes(f.size)}</span>
                  <button aria-label={`Remove ${f.name}`} className="text-slate-500 hover:text-rose-300" onClick={() => setFiles(files.filter((x) => x !== f))}>
                    <X className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="3 · Run mode">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={clsx("cursor-pointer rounded-xl border p-4", !unattended ? "border-indigo-400/50 bg-indigo-500/5" : "border-white/10")}>
              <input type="radio" className="mr-2 accent-indigo-500" checked={!unattended} onChange={() => setUnattended(false)} />
              <span className="font-medium text-white">Interactive</span>
              <p className="mt-1 text-xs text-slate-400">Answer up to 5 clarifying questions and review requirements before generation.</p>
              {!unattended && (
                <label className="mt-3 flex items-center gap-2 text-xs text-slate-300">
                  <input type="checkbox" className="accent-indigo-500" checked={approval} onChange={(e) => setApproval(e.target.checked)} />
                  Require my approval of the requirements (human checkpoint)
                </label>
              )}
            </label>
            <label className={clsx("cursor-pointer rounded-xl border p-4", unattended ? "border-indigo-400/50 bg-indigo-500/5" : "border-white/10")}>
              <input type="radio" className="mr-2 accent-indigo-500" checked={unattended} onChange={() => setUnattended(true)} />
              <span className="font-medium text-white">Unattended</span>
              <p className="mt-1 text-xs text-slate-400">The interviewer's suggested answers are used (clearly labelled) and the run goes straight to the report.</p>
            </label>
          </div>
        </Card>

        {error && <ErrorBanner message={error} />}
        <div className="flex justify-end">
          <button className="btn-primary px-6 py-3" disabled={!!busy} onClick={submit}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Hammer className="h-4 w-4" />}
            {busy ?? "Generate agent"}
          </button>
        </div>
      </div>
    </div>
  );
}
