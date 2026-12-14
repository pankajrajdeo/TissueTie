import { useCallback, useEffect, useRef, useState } from 'react';

export interface Requested<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

export const useRequest = <T>(
  load: ((signal: AbortSignal) => Promise<T>) | null,
  deps: unknown[],
  pollMs?: (data: T | null) => number | null
): Requested<T> => {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(load));
  const [tick, setTick] = useState(0);
  const latest = useRef(data);
  latest.current = data;

  useEffect(() => {
    if (!load) {
      setData(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const run = async (first: boolean) => {
      if (first) setLoading(true);
      try {
        const next = await load(controller.signal);
        if (controller.signal.aborted) return;
        setData(next);
        setError(null);
        const wait = pollMs?.(next) ?? null;
        if (wait) timer = setTimeout(() => void run(false), wait);
      } catch (e) {
        if (!controller.signal.aborted) setError((e as Error).message);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };
    void run(true);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [...deps, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { data, error, loading, reload };
};
