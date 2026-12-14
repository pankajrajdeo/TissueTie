import { useEffect, useState } from 'react';

import { type PointBuffer, getPoints } from '../api/endpoints';
import type { SectionDetail } from '../api/types';

export const usePoints = (
  detail: SectionDetail | null,
  frame: 'stored' | 'start',
  wanted = true
) => {
  const [points, setPoints] = useState<PointBuffer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const key = detail
    ? `${detail.project}|${detail.section}|${detail.layer}|${JSON.stringify(detail.matrix)}|${frame}`
    : null;

  useEffect(() => {
    if (!detail || !wanted || detail.points.count === 0) {
      setPoints(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    getPoints(detail.points.url, frame, controller.signal)
      .then((p) => !controller.signal.aborted && setPoints(p))
      .catch(
        (e: Error) => !controller.signal.aborted && setError(e.message)
      )
      .finally(() => !controller.signal.aborted && setLoading(false));
    return () => controller.abort();
  }, [key, wanted]);

  return { points, error, loading };
};
