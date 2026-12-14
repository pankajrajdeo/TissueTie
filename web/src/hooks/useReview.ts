import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  getSection,
  previewCorrection,
  recordDecision,
  saveCorrection
} from '../api/endpoints';
import type { Correction, Measurement, SectionRow } from '../api/types';
import { toCorrection } from '../utils/correction';
import {
  type Landmark,
  fitMarks,
  marksResidual,
  pairsOf,
  toBaseFrame
} from '../utils/landmarks';
import {
  type Matrix,
  type Point,
  compose,
  fitAffine,
  identity,
  invert,
  multiply,
  sameMatrix,
  toThree
} from '../utils/matrix';
import { useRequest } from './useRequest';

export interface Outcome {
  kind: 'saved' | 'accepted' | 'flagged';
  message: string;
}

export const useReview = (
  project: string,
  section: string,
  layer: string,
  onChanged: (row: SectionRow) => void
) => {
  const detail = useRequest(
    () => getSection(project, section, layer),
    [project, section, layer]
  );
  const [delta, setDelta] = useState<Matrix>(identity());
  const [marks, setMarks] = useState<Landmark[]>([]);
  const [fitted, setFitted] = useState<Matrix | null>(null);
  const [waiting, setWaiting] = useState<Point | null>(null);
  const [measure, setMeasure] = useState<Measurement | null>(null);
  const [measuring, setMeasuring] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [busy, setBusy] = useState(false);
  const counter = useRef(0);

  useEffect(() => {
    setDelta(identity());
    setMarks([]);
    setFitted(null);
    setWaiting(null);
    setMeasure(null);
    setOutcome(null);
    setFailure(null);
  }, [project, section, layer]);

  const data = detail.data;
  const base = useMemo(
    () => (data?.matrix ? toThree(data.matrix) : null),
    [data]
  );
  const centre: Point = data?.centre_um ?? [0, 0];
  const changed = !sameMatrix(delta, identity());
  const current = useMemo(
    () => (base ? compose(base, delta) : null),
    [base, delta]
  );
  const correction: Correction | null = useMemo(
    () =>
      base && changed
        ? toCorrection(base, delta, centre, fitted ? { matrix: fitted, marks } : null)
        : null,
    [base, delta, changed, fitted, marks, data]
  );
  const key = JSON.stringify(correction);

  useEffect(() => {
    if (!correction || !data?.correctable) {
      setMeasure(null);
      setMeasuring(false);
      return;
    }
    const controller = new AbortController();
    setMeasuring(true);
    const timer = setTimeout(() => {
      previewCorrection(project, section, layer, correction, controller.signal)
        .then((m) => {
          setMeasure(m);
          setFailure(null);
        })
        .catch((e: Error) => !controller.signal.aborted && setFailure(e.message))
        .finally(() => !controller.signal.aborted && setMeasuring(false));
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [key, data?.correctable]);

  const apply = useCallback((op: Matrix) => {
    setOutcome(null);
    setDelta((d) => multiply(op, d));
  }, []);
  const reset = useCallback(() => {
    setDelta(identity());
    setMarks([]);
    setFitted(null);
    setWaiting(null);
    setMeasure(null);
  }, []);

  const pick = useCallback(
    (shownUm: Point, snappedPoint: Point | null) => {
      if (!waiting) {
        setWaiting(shownUm);
        return;
      }
      const cell = snappedPoint ?? shownUm;
      setMarks((m) => [
        ...m,
        { id: ++counter.current, heUm: waiting, baseUm: toBaseFrame(delta, cell) }
      ]);
      setWaiting(null);
    },
    [waiting, delta]
  );
  const removeMark = useCallback(
    (id: number) => setMarks((m) => m.filter((x) => x.id !== id)),
    []
  );
  const startFromMatrix = useCallback(
    (matrix: number[][]) => {
      const inverse = base ? invert(base) : null;
      if (!inverse) return false;
      setOutcome(null);
      setMarks([]);
      setFitted(null);
      setWaiting(null);
      setDelta(multiply(toThree(matrix), inverse));
      return true;
    },
    [base]
  );
  const fit = useCallback(() => {
    const result = fitMarks(marks);
    if (result) {
      setDelta(result);
      setFitted(result);
    }
  }, [marks]);

  const save = useCallback(async () => {
    if (!correction) return;
    setBusy(true);
    try {
      const result = await saveCorrection(project, section, layer, correction);
      setOutcome({
        kind: 'saved',
        message: result.measurement.measured
          ? 'Saved and measured. The new alignment is stored.'
          : 'Saved, but it could not be measured.'
      });
      setFailure(null);
      reset();
      detail.reload();
      onChanged(result.row);
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [project, section, layer, correction, onChanged, detail.reload]);

  const decide = useCallback(
    async (decision: 'accepted' | 'flagged') => {
      setBusy(true);
      try {
        const result = await recordDecision(project, section, layer, decision);
        setOutcome({
          kind: decision,
          message:
            decision === 'accepted'
              ? 'Accepted: you looked at it and kept it as it is.'
              : 'Flagged for a re-check. The tier is unchanged.'
        });
        setFailure(null);
        detail.reload();
        onChanged(result.row);
      } catch (e) {
        setFailure((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [project, section, layer, onChanged, detail.reload]
  );

  const live = useMemo(
    () => ({
      loading: detail.loading,
      error: detail.error ?? failure
    }),
    [detail.loading, detail.error, failure]
  );

  return {
    detail: data,
    ...live,
    reload: detail.reload,
    base,
    centre,
    delta,
    current,
    changed,
    marks,
    waiting,
    measure,
    measuring,
    outcome,
    busy,
    pairs: pairsOf(marks),
    residuals: marksResidual(delta, marks),
    canFit:
      data?.kind !== 'warp' && marks.length >= 3 && fitAffine(pairsOf(marks)) !== null,
    apply,
    reset,
    pick,
    removeMark,
    startFromMatrix,
    fit,
    save,
    decide
  };
};
