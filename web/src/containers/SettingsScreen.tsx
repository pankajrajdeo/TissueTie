import { RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { ApiError } from "../api/client";
import type { SettingField, SettingValue, Settings } from "../api/types";
import SettingControl from "../components/SettingControl";
import Notice from "../components/ui/Notice";
import Panel from "../components/ui/Panel";
import { Spinner } from "../components/ui/Progress";
import { useSettings } from "../hooks/useSettings";
import { plainMessage } from "../utils/sentences";
import { plural } from "../utils/format";
import { changedKeys } from "../utils/settingsMap";

export const SHOWN = [
  "limits.nucleus_um",
  "limits.tissue_um",
  "limits.region_um",
  "overlay.compare",
  "overlay.point_scale",
  "overlay.opacity",
  "methods.allow_warp",
];

const GROUPS: { id: string; title: string; blurb: string; keys: string[] }[] = [
  {
    id: "limits",
    title: "Error limits",
    blurb:
      "How accurate an alignment has to be to earn each tier. A limit you change is written on the report.",
    keys: SHOWN.slice(0, 3),
  },
  {
    id: "view",
    title: "How a section opens",
    blurb: "The view and the points you see first.",
    keys: SHOWN.slice(3, 6),
  },
  { id: "methods", title: "Warping", blurb: "", keys: SHOWN.slice(6) },
];

const same = (a: SettingValue, b: SettingValue) =>
  JSON.stringify(a) === JSON.stringify(b);

const SettingsScreen = () => {
  const { response, error, loading, save, reset, reload } = useSettings();
  const [draft, setDraft] = useState<Settings>({});
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const merged = useMemo(
    () => ({ ...(response?.values ?? {}), ...draft }),
    [response, draft],
  );
  const pending = useMemo(
    () => changedKeys(response?.values ?? {}, merged),
    [response, merged],
  );
  const nPending = Object.keys(pending).length;

  if (loading && !response)
    return (
      <div className="card flex justify-center p-12">
        <Spinner label="Loading settings" />
      </div>
    );
  if (!response)
    return (
      <Notice
        tone="error"
        action={
          <button type="button" className="btn btn-sm" onClick={reload}>
            Try again
          </button>
        }
      >
        Could not load the settings. {error}
      </Notice>
    );

  const set = (key: string, value: SettingValue) => {
    setDone(null);
    setProblems((p) => {
      const { [key]: _drop, ...rest } = p;
      return rest;
    });
    setDraft((d) => ({ ...d, [key]: value }));
  };

  const run = async (action: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setFailure(null);
    setProblems({});
    try {
      await action();
      setDraft({});
      setDone(message);
    } catch (e) {
      if (e instanceof ApiError && e.fields) setProblems(e.fields);
      setFailure(plainMessage((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <div>
        <h1 className="text-lg">Settings</h1>
        <p className="m-0 mt-0.5 text-sm text-muted">
          {response.scope === "project"
            ? "These settings belong to this project."
            : "These settings apply to every project that does not set its own."}{" "}
          They are stored in{" "}
          <code className="rounded bg-sunken px-1 font-mono text-xs">
            {response.file}
          </code>
          , and the command line reads the same file, so both behave the same.
        </p>
      </div>
      {failure ? <Notice tone="error">{failure}</Notice> : null}
      {done ? <Notice tone="info">{done}</Notice> : null}
      {GROUPS.map((g) => {
        const fields = g.keys
          .map((k) => response.fields.find((f) => f.key === k))
          .filter((f): f is SettingField => !!f);
        if (!fields.length) return null;
        return (
          <Panel key={g.id} id={`g-${g.id}`} title={g.title}>
            {g.blurb ? (
              <p className="m-0 -mt-1 mb-1 text-sm text-muted">{g.blurb}</p>
            ) : null}
            <div>
              {fields.map((f) => {
                const value = merged[f.key] ?? f.default;
                const custom = !same(value, f.default);
                return (
                  <div key={f.key}>
                    <SettingControl
                      field={f}
                      value={value}
                      invalid={problems[f.key] ?? null}
                      onChange={(v) => set(f.key, v)}
                      custom={custom}
                      onReset={() => set(f.key, f.default)}
                    />
                  </div>
                );
              })}
            </div>
          </Panel>
        );
      })}
      <Panel id="g-shortcuts" title="Keyboard shortcuts">
        <p className="m-0 mb-3 text-sm text-muted">
          The letter keys of the review screen. Arrow keys always move the
          points. To change a key, edit the shortcuts section of the settings
          file.
        </p>
        <ul className="m-0 grid list-none grid-cols-1 gap-x-8 gap-y-1.5 p-0 sm:grid-cols-2">
          {response.fields
            .filter((f) => f.group === "shortcuts")
            .map((f) => (
              <li
                key={f.key}
                className="flex items-center justify-between gap-3 text-sm"
              >
                {f.label}
                <span className="kbd">
                  {String(merged[f.key] ?? f.default).toUpperCase()}
                </span>
              </li>
            ))}
        </ul>
      </Panel>
      <div className="sticky bottom-0 z-20 -mx-4 border-t border-border bg-surface">
        <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
          <span className="mr-auto text-sm text-muted" aria-live="polite">
            {nPending
              ? `${plural(nPending, "change")} not saved yet`
              : "No unsaved changes"}
          </span>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => {
              if (
                window.confirm(
                  "Reset these settings to their defaults? Your saved choices for them are removed.",
                )
              )
                void run(
                  () => reset(SHOWN),
                  "These settings are back to their defaults.",
                );
            }}
          >
            Reset these settings
          </button>
          <button
            type="button"
            className="btn"
            disabled={!nPending || busy}
            onClick={() => setDraft({})}
          >
            Discard changes
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!nPending || busy}
            onClick={() =>
              void run(
                () => save(pending),
                "Saved. The command line will use the same values.",
              )
            }
          >
            Save settings
          </button>
        </div>
      </div>
    </div>
  );
};

export default SettingsScreen;
