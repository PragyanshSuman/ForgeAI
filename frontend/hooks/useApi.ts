"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Fetch data once (and on demand). */
export function useApi<T>(fetcher: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const d = await fetchRef.current();
      setData(d);
      setError(null);
    } catch (e: any) {
      setError(e?.message || "Request failed");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, loading, reload, setData };
}

/** Poll an endpoint while `active(data)` is true. Polling stops automatically on terminal states. */
export function usePolling<T>(
  fetcher: () => Promise<T>,
  { intervalMs = 2500, active = () => true }: { intervalMs?: number; active?: (d: T | null) => boolean } = {},
  deps: unknown[] = [],
) {
  const state = useApi(fetcher, deps);
  const activeRef = useRef(active);
  activeRef.current = active;

  useEffect(() => {
    if (!activeRef.current(state.data)) return;
    const id = setInterval(async () => {
      if (document.hidden) return;
      try {
        const d = await fetcher();
        state.setData(d);
      } catch {
        /* keep last good data; transient errors are common while the backend is busy */
      }
    }, intervalMs);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.data, intervalMs, ...deps]);

  return state;
}
