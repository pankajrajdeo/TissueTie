const DevBanner = ({ title, notes }: { title: string; notes: string[] }) => (
  <div className="border-b border-border bg-sunken text-xs text-muted">
    <details className="mx-auto max-w-[1560px] px-4 py-1.5">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-sm outline-offset-2 [&::-webkit-details-marker]:hidden">
        <span className="font-semibold uppercase tracking-wide">{title}</span>
        <span>Not the real backend. What is real and what is not: open this note.</span>
      </summary>
      <ul className="m-0 mt-1.5 flex list-disc flex-col gap-1 pl-8 pb-1">
        {notes.map((n, i) => (
          <li key={i}>{n}</li>
        ))}
      </ul>
    </details>
  </div>
);

export default DevBanner;
