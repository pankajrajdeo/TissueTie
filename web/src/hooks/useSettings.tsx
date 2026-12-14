import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from 'react';

import { getSettings, putSettings, resetSettings } from '../api/endpoints';
import type { Settings, SettingsResponse } from '../api/types';
import { displayOf, densityOf, resolveTheme, themeOf, withFallback } from '../utils/settingsMap';

interface Value {
  values: Settings;
  response: SettingsResponse | null;
  error: string | null;
  loading: boolean;
  save: (changes: Settings) => Promise<SettingsResponse>;
  reset: (keys?: string[]) => Promise<SettingsResponse>;
  reload: () => void;
}

const Context = createContext<Value | null>(null);

export const SettingsProvider = ({
  project,
  children
}: {
  project: string | null;
  children: ReactNode;
}) => {
  const [response, setResponse] = useState<SettingsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    getSettings(project ?? undefined)
      .then((r) => {
        if (!alive) return;
        setResponse(r);
        setError(null);
      })
      .catch((e: Error) => alive && setError(e.message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [project, tick]);

  const values = useMemo(() => withFallback(response?.values), [response]);

  useEffect(() => {
    const root = document.documentElement;
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const apply = () => {
      root.dataset.theme = resolveTheme(themeOf(values), !!media?.matches);
      root.dataset.density = densityOf(values);
    };
    apply();
    media?.addEventListener?.('change', apply);
    return () => media?.removeEventListener?.('change', apply);
  }, [values]);

  const save = useCallback(
    async (changes: Settings) => {
      const next = await putSettings(changes, project ?? undefined);
      setResponse(next);
      return next;
    },
    [project]
  );
  const reset = useCallback(
    async (keys?: string[]) => {
      const next = await resetSettings(keys, project ?? undefined);
      setResponse(next);
      return next;
    },
    [project]
  );
  const reload = useCallback(() => setTick((n) => n + 1), []);

  return (
    <Context.Provider value={{ values, response, error, loading, save, reset, reload }}>
      {children}
    </Context.Provider>
  );
};

export const useSettings = () => {
  const value = useContext(Context);
  if (!value) throw new Error('useSettings needs a SettingsProvider');
  return value;
};

export const useDisplay = () => displayOf(useSettings().values);
