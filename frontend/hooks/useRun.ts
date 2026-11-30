"use client";

import { api } from "@/lib/api";
import type { Run } from "@/types";
import { usePolling } from "./useApi";

const LIVE = new Set(["queued", "running"]);

export function isLive(run: Run | null) {
  return !!run && (LIVE.has(run.status) || !!run.active);
}

/** Live run status; polls every 2.5s while the backend is executing. */
export function useRun(id: string) {
  return usePolling(() => api.run(id), { intervalMs: 2500, active: (r) => r === null || isLive(r) }, [id]);
}
