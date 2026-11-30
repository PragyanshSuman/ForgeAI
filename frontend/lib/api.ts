import type {
  AgentDefinition,
  AgentResponse,
  AgentSummary,
  Dashboard,
  EvaluationsBundle,
  IterationLog,
  RequirementsBundle,
  Run,
  ScorecardRow,
} from "@/types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, cache: "no-store" });
  } catch {
    throw new ApiError(0, "network_error", `Cannot reach the ForgeAI backend at ${API_URL}. Is it running?`);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let body: any = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { message: text };
  }
  if (!res.ok) {
    const details = body?.details;
    let msg = body?.message || body?.detail || `Request failed (${res.status})`;
    if (details?.errors?.length) msg += ": " + details.errors.map((e: any) => `${e.loc?.slice(-1)[0]} ${e.msg}`).join("; ");
    if (details?.rejected?.length) msg += ": " + details.rejected.map((r: any) => `${r.filename} (${r.reason})`).join("; ");
    throw new ApiError(res.status, body?.error || "error", msg, details);
  }
  return body as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: (deep = false) => request<Record<string, any>>(`/api/health${deep ? "?deep=true" : ""}`),
  dashboard: () => request<Dashboard>("/api/dashboard"),
  tools: () => request<any[]>("/api/tools"),
  runs: () => request<Run[]>("/api/runs"),
  run: (id: string) => request<Run>(`/api/runs/${id}/status`),
  createRun: (body: { brief: string; auto_answer: boolean; require_approval: boolean; auto_approve?: boolean }) =>
    request<Run>("/api/runs", json("POST", body)),
  deleteRun: (id: string) => request<void>(`/api/runs/${id}`, { method: "DELETE" }),
  upload: (id: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f, f.name));
    return request<{ files: { filename: string; bytes: number }[]; rejected: { filename: string; reason: string }[] }>(
      `/api/runs/${id}/documents`,
      { method: "POST", body: fd },
    );
  },
  documents: (id: string) => request<{ files: string[]; summaries: any[] | null }>(`/api/runs/${id}/documents`),
  start: (id: string) => request<Run>(`/api/runs/${id}/start`, { method: "POST" }),
  requirements: (id: string) => request<RequirementsBundle>(`/api/runs/${id}/requirements`),
  clarify: (id: string, answers: { question: string; answer: string }[]) =>
    request<Run>(`/api/runs/${id}/clarifications`, json("POST", { answers, use_defaults_for_blank: true })),
  approve: (id: string, approved: boolean, edits?: Record<string, unknown>) =>
    request<Run>(`/api/runs/${id}/approve`, json("POST", { approved, edits })),
  agent: (id: string) =>
    request<{ definition: AgentDefinition; markdown: string | null; versions: AgentDefinition[] }>(`/api/runs/${id}/agent`),
  evaluations: (id: string) => request<EvaluationsBundle>(`/api/runs/${id}/evaluations`),
  iterations: (id: string) => request<{ logs: IterationLog[]; scorecard: ScorecardRow[] }>(`/api/runs/${id}/iterations`),
  report: (id: string) => request<{ report: Record<string, any>; markdown: string }>(`/api/runs/${id}/report`),
  artifacts: (id: string) => request<{ path: string; bytes: number }[]>(`/api/runs/${id}/artifacts`),
  artifactText: async (id: string, path: string) => {
    const res = await fetch(`${API_URL}/api/runs/${id}/artifacts/${path}`, { cache: "no-store" });
    if (!res.ok) throw new ApiError(res.status, "error", `Could not load ${path}`);
    return res.text();
  },
  artifactUrl: (id: string, path: string) => `${API_URL}/api/runs/${id}/artifacts/${path}`,
  downloadUrl: (id: string) => `${API_URL}/api/runs/${id}/download`,
  agents: () => request<AgentSummary[]>("/api/agents"),
  agentDefinition: (id: string) => request<AgentDefinition>(`/api/agents/${id}`),
  chat: (id: string, message: string, history: { role: string; content: string }[]) =>
    request<AgentResponse & { agent_name: string; definition_version: number }>(
      `/api/agents/${id}/chat`,
      json("POST", { message, history }),
    ),
};
