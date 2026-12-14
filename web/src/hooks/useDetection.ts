import { useEffect, useState } from 'react';

import { inspectFiles } from '../api/endpoints';
import type { Detection } from '../api/types';

export interface SectionInput {
  tissue_image: string;
  molecular: string[];
  reference_image: string;
  alignment_file: string;
}

export const emptySection = (): SectionInput => ({
  tissue_image: '',
  molecular: [''],
  reference_image: '',
  alignment_file: ''
});

export const hasAnyPath = (s: SectionInput) =>
  s.tissue_image.trim() !== '' || s.molecular.some((m) => m.trim() !== '');

export const useDetection = (input: SectionInput) => {
  const [detection, setDetection] = useState<Detection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const key = JSON.stringify(input);

  useEffect(() => {
    if (!hasAnyPath(input)) {
      setDetection(null);
      setError(null);
      setLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    const timer = setTimeout(() => {
      inspectFiles({
        tissue_image: input.tissue_image.trim() || null,
        molecular: input.molecular.map((m) => m.trim()).filter(Boolean),
        reference_image: input.reference_image.trim() || undefined,
        alignment_file: input.alignment_file.trim() || undefined
      })
        .then((d) => {
          if (!alive) return;
          setDetection(d);
          setError(null);
        })
        .catch((e: Error) => alive && setError(e.message))
        .finally(() => alive && setLoading(false));
    }, 400);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key]);

  return { detection, error, loading };
};
