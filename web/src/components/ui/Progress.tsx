const Progress = ({ done, total, label }: { done: number; total: number; label: string }) => {
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={total || 100}
      aria-valuenow={done}
      className="h-2 w-full overflow-hidden rounded-full bg-sunken"
    >
      <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${pct}%` }} />
    </div>
  );
};

export const Spinner = ({ label }: { label: string }) => (
  <span role="status" className="inline-flex items-center gap-2 text-sm text-muted">
    <span
      aria-hidden
      className="size-4 animate-spin rounded-full border-2 border-border border-t-accent motion-reduce:animate-none"
    />
    {label}
  </span>
);

export default Progress;
