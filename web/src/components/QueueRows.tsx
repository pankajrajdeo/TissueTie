import { Check } from 'lucide-react';

import type { SectionRow } from '../api/types';
import { type Display, formatCount, formatLength } from '../utils/format';
import { methodLabel, needsPerson, pairKey } from '../utils/queue';
import { reasonLines } from '../utils/quality';
import { STATUS_LABEL } from '../utils/tiers';
import Thumb from './Thumb';
import TierBadge, { ProposedTag } from './TierBadge';
import { cn } from './ui/cn';

interface Props {
  rows: SectionRow[];
  selected: Set<string>;
  multiLayer: boolean;
  display: Display;
  onToggle: (row: SectionRow) => void;
  onToggleAll: (on: boolean) => void;
  hrefFor: (row: SectionRow) => string;
}

const Why = ({ row }: { row: SectionRow }) => {
  const lines = reasonLines(row, null);
  if (needsPerson(row))
    return (
      <div className="flex flex-col gap-0.5 text-xs text-foreground">
        {row.status === 'flagged' ? <p className="m-0">You flagged this for a re-check.</p> : null}
        {lines.length ? (
          lines.map((line) => (
            <p key={line} className="m-0 first-letter:uppercase">
              {line}
            </p>
          ))
        ) : (
          <p className="m-0">A person has to look at this one.</p>
        )}
      </div>
    );
  return (
    <p className="m-0 flex items-center gap-1 text-xs text-muted">
      {row.status === 'verified' ? <Check className="size-3.5 text-tier-cell" aria-hidden /> : null}
      {STATUS_LABEL[row.status]}
    </p>
  );
};

const Name = ({ row, multiLayer, href }: { row: SectionRow; multiLayer: boolean; href: string }) => (
  <div className="min-w-0">
    <a
      href={href}
      className="block truncate font-medium text-foreground underline-offset-2 hover:underline"
      title={row.section}
    >
      {row.section}
    </a>
    <p className="m-0 truncate text-xs text-muted">
      {[row.group, row.subject && row.subject !== row.group ? row.subject : null, multiLayer ? row.layer : null]
        .filter(Boolean)
        .join(' · ')}
    </p>
  </div>
);

const Error = ({ row, display }: { row: SectionRow; display: Display }) => (
  <span className="num whitespace-nowrap">
    {row.residual_um === null ? (
      <span className="text-muted">not measured</span>
    ) : (
      <>
        <span className="font-semibold">{formatLength(row.residual_um, display)}</span>
      </>
    )}
  </span>
);

const QueueRows = ({ rows, selected, multiLayer, display, onToggle, onToggleAll, hrefFor }: Props) => {
  const all = rows.length > 0 && rows.every((r) => selected.has(pairKey(r)));
  return (
    <>
      <div className="card hidden overflow-x-auto md:block">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">
            Sections, those that need a person first. Error is measured on tissue the fit did not see.
          </caption>
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted">
              <th scope="col" className="w-10 py-2 pl-4 pr-1">
                <input
                  type="checkbox"
                  aria-label="Select every section in the list"
                  checked={all}
                  onChange={(e) => onToggleAll(e.target.checked)}
                />
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">Section</th>
              <th scope="col" className="py-2 pr-3 font-medium">Usable for</th>
              <th scope="col" className="py-2 pr-3 text-right font-medium">Error on unseen tissue</th>
              <th scope="col" className="py-2 pr-3 font-medium">Method</th>
              <th scope="col" className="py-2 pr-4 font-medium">What happens next</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const key = pairKey(row);
              return (
                <tr
                  key={key}
                  className={cn(
                    'border-b border-border last:border-b-0 hover:bg-sunken/60',
                    selected.has(key) && 'bg-accent-soft/60'
                  )}
                >
                  <td className="pl-4 pr-1 align-middle">
                    <input
                      type="checkbox"
                      aria-label={`Select ${row.section}`}
                      checked={selected.has(key)}
                      onChange={() => onToggle(row)}
                    />
                  </td>
                  <td className="max-w-[22rem] py-[var(--row-y)] pr-3">
                    <div className="flex items-center gap-3">
                      <Thumb src={row.thumbnail} alt={row.section} />
                      <Name row={row} multiLayer={multiLayer} href={hrefFor(row)} />
                    </div>
                  </td>
                  <td className="pr-3 align-middle">
                    <div className="flex flex-col items-start gap-1">
                      <TierBadge tier={row.tier} />
                      {row.proposed_unverified ? <ProposedTag /> : null}
                    </div>
                  </td>
                  <td className="pr-3 text-right align-middle"><Error row={row} display={display} /></td>
                  <td className="max-w-[12rem] pr-3 align-middle text-xs text-muted">
                    {methodLabel(row)}
                    {row.n_points ? (
                      <span className="num block text-subtle">
                        {formatCount(row.n_points, display)} {row.unit === 'cell' ? 'cells' : row.unit === 'bin' ? 'bins' : 'spots'}
                      </span>
                    ) : null}
                  </td>
                  <td className="max-w-[22rem] py-2 pr-4 align-middle"><Why row={row} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <ul className="m-0 flex list-none flex-col gap-2 p-0 md:hidden">
        {rows.map((row) => {
          const key = pairKey(row);
          return (
            <li
              key={key}
              className={cn('card flex gap-3 p-3', selected.has(key) && 'border-accent bg-accent-soft/60')}
            >
              <input
                type="checkbox"
                className="mt-1 shrink-0"
                aria-label={`Select ${row.section}`}
                checked={selected.has(key)}
                onChange={() => onToggle(row)}
              />
              <Thumb src={row.thumbnail} alt={row.section} />
              <div className="flex min-w-0 flex-1 flex-col gap-1.5 [overflow-wrap:anywhere]">
                <Name row={row} multiLayer={multiLayer} href={hrefFor(row)} />
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <TierBadge tier={row.tier} />
                  {row.proposed_unverified ? <ProposedTag /> : null}
                  <Error row={row} display={display} />
                </div>
                <p className="m-0 text-xs text-muted">{methodLabel(row)}</p>
                <Why row={row} />
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
};

export default QueueRows;
