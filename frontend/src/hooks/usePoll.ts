import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { errorMessage } from "../services/api";

interface State<T> { key: string; data: T | null; error: string | null }

/**
 * Fetch now and every `ms` (0 = once) while the tab is visible.
 * Keeps the last good data on transient errors; ignores responses for stale `deps`.
 */
export function usePoll<T>(fn: () => Promise<T>, ms = 5000, deps: unknown[] = []) {
  const key = JSON.stringify(deps);
  const [state, setState] = useState<State<T>>({ key, data: null, error: null });
  const fnRef = useRef(fn);
  const keyRef = useRef(key);
  useLayoutEffect(() => {
    fnRef.current = fn;
    keyRef.current = key;
  });

  const refresh = useCallback(async () => {
    try {
      const data = await fnRef.current();
      if (keyRef.current === key) setState({ key, data, error: null });
    } catch (e) {
      if (keyRef.current === key) setState((s) => ({ key, data: s.key === key ? s.data : null, error: errorMessage(e) }));
    }
  }, [key]);

  useEffect(() => {
    refresh();
    if (!ms) return;
    const id = setInterval(() => document.visibilityState === "visible" && refresh(), ms);
    return () => clearInterval(id);
  }, [refresh, ms]);

  const fresh = state.key === key;
  return {
    data: fresh ? state.data : null,
    error: fresh ? state.error : null,
    loading: !fresh || (state.data === null && state.error === null),
    refresh,
  };
}
