import { useCallback, useEffect, useRef, useState } from 'react';

import {
  type Point,
  type Size,
  type ViewState,
  fitBox,
  screenToPx
} from '../utils/coords';

export interface Gesture {
  onPoint: (um: Point) => void;
  swipe: { active: boolean; x: () => number; set: (fraction: number) => void };
}

const ZOOM_STEP = 1.25;

export const useViewer = (
  bounds: [number, number, number, number] | null,
  size: Size,
  gesture: Gesture
) => {
  const [view, setView] = useState<ViewState>({ center: [0, 0], scale: 1 });
  const fitted = useRef<string | null>(null);
  const touched = useRef(false);
  const latest = useRef(view);
  latest.current = view;
  const sizeRef = useRef(size);
  sizeRef.current = size;
  const gestureRef = useRef(gesture);
  gestureRef.current = gesture;

  const fit = useCallback(() => {
    if (!bounds || !sizeRef.current.width) return;
    touched.current = false;
    setView(fitBox(bounds, sizeRef.current, 0.03));
  }, [bounds]);

  const boundsKey = bounds ? bounds.join(',') : null;
  useEffect(() => {
    if (!bounds || !size.width || !size.height) return;
    if (fitted.current === boundsKey && touched.current) return;
    if (fitted.current !== boundsKey) touched.current = false;
    fitted.current = boundsKey;
    setView(fitBox(bounds, size, 0.03));
  }, [boundsKey, size.width, size.height]);

  const zoomAt = useCallback((factor: number, at: Point | null) => {
    touched.current = true;
    setView((v) => {
      const s = sizeRef.current;
      const anchor = at ?? [s.width / 2, s.height / 2];
      const before = screenToPx(anchor as Point, v, s);
      const scale = Math.min(Math.max(v.scale * factor, 1 / 2000), 400);
      const next = { ...v, scale };
      const after = screenToPx(anchor as Point, next, s);
      return {
        scale,
        center: [v.center[0] + before[0] - after[0], v.center[1] + before[1] - after[1]]
      };
    });
  }, []);

  const zoomIn = useCallback(() => zoomAt(ZOOM_STEP, null), [zoomAt]);
  const zoomOut = useCallback(() => zoomAt(1 / ZOOM_STEP, null), [zoomAt]);

  const bind = useCallback(
    (el: HTMLElement | null) => {
      if (!el) return () => undefined;
      const pointers = new Map<number, Point>();
      let drag: { start: Point; center: Point; moved: boolean } | null = null;
      let pinch: { dist: number; scale: number } | null = null;
      let swiping = false;
      const local = (e: PointerEvent): Point => {
        const r = el.getBoundingClientRect();
        return [e.clientX - r.left, e.clientY - r.top];
      };
      const down = (e: PointerEvent) => {
        el.setPointerCapture(e.pointerId);
        const p = local(e);
        pointers.set(e.pointerId, p);
        const g = gestureRef.current.swipe;
        if (g.active && Math.abs(p[0] - g.x()) < 16 && pointers.size === 1) {
          swiping = true;
          return;
        }
        if (pointers.size === 2) {
          const [a, b] = [...pointers.values()];
          pinch = {
            dist: Math.hypot(a[0] - b[0], a[1] - b[1]),
            scale: latest.current.scale
          };
          drag = null;
          return;
        }
        drag = { start: p, center: latest.current.center, moved: false };
      };
      const move = (e: PointerEvent) => {
        const p = local(e);
        if (pointers.has(e.pointerId)) pointers.set(e.pointerId, p);
        if (swiping) {
          gestureRef.current.swipe.set(
            Math.min(1, Math.max(0, p[0] / (sizeRef.current.width || 1)))
          );
          return;
        }
        if (pinch && pointers.size === 2) {
          const [a, b] = [...pointers.values()];
          const dist = Math.hypot(a[0] - b[0], a[1] - b[1]);
          const target = pinch.scale * (dist / pinch.dist);
          zoomAt(target / latest.current.scale, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
          return;
        }
        if (!drag) return;
        const dx = p[0] - drag.start[0];
        const dy = p[1] - drag.start[1];
        if (!drag.moved && Math.hypot(dx, dy) < 4) return;
        drag.moved = true;
        touched.current = true;
        const scale = latest.current.scale;
        setView((v) => ({
          scale: v.scale,
          center: [drag!.center[0] - dx / scale, drag!.center[1] - dy / scale]
        }));
      };
      const up = (e: PointerEvent) => {
        const p = local(e);
        pointers.delete(e.pointerId);
        if (pointers.size < 2) pinch = null;
        if (swiping) {
          swiping = false;
          return;
        }
        if (drag && !drag.moved && e.type === 'pointerup') {
          gestureRef.current.onPoint(screenToPx(p, latest.current, sizeRef.current));
        }
        drag = null;
      };
      const wheel = (e: WheelEvent) => {
        e.preventDefault();
        const r = el.getBoundingClientRect();
        zoomAt(Math.exp(-e.deltaY * 0.0015), [e.clientX - r.left, e.clientY - r.top]);
      };
      const dbl = (e: MouseEvent) => {
        const r = el.getBoundingClientRect();
        zoomAt(2, [e.clientX - r.left, e.clientY - r.top]);
      };
      el.addEventListener('pointerdown', down);
      el.addEventListener('pointermove', move);
      el.addEventListener('pointerup', up);
      el.addEventListener('pointercancel', up);
      el.addEventListener('wheel', wheel, { passive: false });
      el.addEventListener('dblclick', dbl);
      return () => {
        el.removeEventListener('pointerdown', down);
        el.removeEventListener('pointermove', move);
        el.removeEventListener('pointerup', up);
        el.removeEventListener('pointercancel', up);
        el.removeEventListener('wheel', wheel);
        el.removeEventListener('dblclick', dbl);
      };
    },
    [zoomAt]
  );

  return { view, fit, zoomIn, zoomOut, bind };
};
