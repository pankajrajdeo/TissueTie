import { useEffect, useRef } from 'react';

import { type Scene, drawScene } from '../renderers/viewerDraw';

interface Props {
  scene: Scene | null;
  label: string;
  cursor: string;
  attach: (el: HTMLElement | null) => (() => void) | void;
}

const ViewerCanvas = ({ scene, label, cursor, attach }: Props) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const frame = useRef(0);

  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const detach = attach(el);
    return () => {
      if (typeof detach === 'function') detach();
    };
  }, [attach]);

  useEffect(() => {
    const el = canvas.current;
    if (!el || !scene) return;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const w = Math.max(1, Math.round(scene.size.width * scene.dpr));
      const h = Math.max(1, Math.round(scene.size.height * scene.dpr));
      if (el.width !== w) el.width = w;
      if (el.height !== h) el.height = h;
      const ctx = el.getContext('2d');
      if (ctx) drawScene(ctx, scene);
    });
    return () => cancelAnimationFrame(frame.current);
  }, [scene]);

  return (
    <canvas
      ref={canvas}
      role="img"
      aria-label={label}
      className="absolute inset-0 size-full touch-none"
      style={{ cursor }}
    />
  );
};

export default ViewerCanvas;
