import type { SectionDetail } from '../api/types';
import { type Display, formatLength } from '../utils/format';
import { narrate } from '../utils/narrate';
import TierBadge from './TierBadge';
import { url } from '../api/client';

const TriedPanel = ({ detail, display }: { detail: SectionDetail; display: Display }) => {
  const lines = narrate(detail, display);
  const len = (v: number | null) => formatLength(v, display, 'none');
  return (
    <div className="flex flex-col gap-4">
      <ul className="m-0 flex list-none flex-col gap-2 p-0 text-sm">
        {lines.map((l, i) => (
          <li key={i} className="m-0">
            {l}
          </li>
        ))}
      </ul>
      {detail.candidates.length ? (
        <>
        <ul className="m-0 flex list-none flex-col gap-2 p-0 sm:hidden" aria-label="Every alignment the automatic step tried, best first">
          {detail.candidates.map((c) => (
            <li key={c.id} className="rounded-md border border-border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{c.label}</span>
                {c.chosen ? <span className="rounded border border-border-strong px-1.5 py-0.5 text-xs font-semibold text-foreground">kept</span> : null}
                <TierBadge tier={c.tier} />
              </div>
              <dl className="m-0 mt-2 grid grid-cols-2 gap-x-3 text-xs text-muted">
                <dt>Unseen tissue</dt>
                <dt>Fitted tissue</dt>
                <dd className="num m-0 text-sm text-foreground">{len(c.unseen_um)}</dd>
                <dd className="num m-0 text-sm text-foreground">{len(c.fitted_um)}</dd>
              </dl>
              <p className="m-0 mt-1.5 text-xs text-muted">{c.note ?? (c.chosen ? 'Kept' : 'Not kept')}</p>
            </li>
          ))}
        </ul>
        <div className="hidden overflow-x-auto sm:block">
          <table className="w-full min-w-[34rem] border-collapse text-sm">
            <caption className="sr-only">Every alignment the automatic step tried, best first</caption>
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted">
                <th scope="col" className="py-1.5 pr-3 font-medium">Tried</th>
                <th scope="col" className="pr-3 font-medium">Usable for</th>
                <th scope="col" className="pr-3 text-right font-medium">Unseen tissue</th>
                <th scope="col" className="pr-3 text-right font-medium">Fitted tissue</th>
                <th scope="col" className="font-medium">Outcome</th>
              </tr>
            </thead>
            <tbody>
              {detail.candidates.map((c) => (
                <tr key={c.id} className="border-b border-border align-top last:border-b-0">
                  <th scope="row" className="py-2 pr-3 text-left font-medium">
                    {c.label}
                    {c.chosen ? <span className="ml-2 rounded border border-border-strong px-1.5 py-0.5 text-xs font-semibold text-foreground">kept</span> : null}
                  </th>
                  <td className="pr-3"><TierBadge tier={c.tier} /></td>
                  <td className="num pr-3 text-right">{len(c.unseen_um)}</td>
                  <td className="num pr-3 text-right">{len(c.fitted_um)}</td>
                  <td className="py-2 text-xs text-muted">{c.note ?? (c.chosen ? 'Kept' : 'Not kept')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      ) : null}
      {detail.picture ? (
        <figure className="m-0 flex flex-col gap-2">
          <img
            src={url(detail.picture)}
            alt={`The automatic step’s own picture of ${detail.section}`}
            className="max-h-[28rem] w-auto max-w-full self-start rounded-md border border-border"
            loading="lazy"
          />
          <figcaption className="text-xs text-muted">The automatic step’s own picture of this alignment.</figcaption>
        </figure>
      ) : null}
      {detail.notes.length ? (
        <ul className="m-0 list-disc pl-5 text-xs text-muted">
          {detail.notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
};

export default TriedPanel;
