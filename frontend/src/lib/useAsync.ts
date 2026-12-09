import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from './format';

export interface AsyncState<T> {
  data: T | undefined;
  error: string | undefined;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (value: T) => void;
}

/** Loads `fn` on mount and whenever `deps` change; `reload` re-runs it on demand. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(true);
  const live = useRef(0);

  const run = useCallback(async () => {
    const ticket = ++live.current;
    setLoading(true);
    setError(undefined);
    try {
      const value = await fn();
      if (ticket === live.current) setData(value);
    } catch (e) {
      if (ticket === live.current) setError(errorMessage(e));
    } finally {
      if (ticket === live.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    void run();
  }, [run]);

  return { data, error, loading, reload: run, setData };
}
