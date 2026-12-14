import type { SectionRow } from '../api/types';
import { type Display, formatLength } from '../utils/format';
import type { MethodCount } from '../utils/report';
import { TIERS, TIER_LOOK, REASON_PLAIN } from '../utils/tiers';
import TierBadge from './TierBadge';

export const ReviewTable = ({
  rows,
  display,
  hrefFor
}: {
  rows: SectionRow[];
  display: Display;
  hrefFor: (r: SectionRow) => string;
}) => (
  <>
    <ul className="m-0 flex list-none flex-col p-0 sm:hidden" aria-label="Sections that need a person, worst first">
      {rows.map((r) => (
        <li key={`${r.section}|${r.layer}`} className="border-b border-border py-2.5 text-sm last:border-b-0">
          <div className="flex items-baseline justify-between gap-3">
            <a href={hrefFor(r)} className="min-w-0 break-all font-medium underline-offset-2 hover:underline">{r.section}</a>
            <span className="num shrink-0">{formatLength(r.residual_um, display)}</span>
          </div>
          <div className="mt-1"><TierBadge tier={r.tier} /></div>
          <p className="m-0 mt-1 text-xs text-muted">
            {r.reasons.map((x) => x.text || REASON_PLAIN[x.code]).join(' ') || 'A person has to look.'}
          </p>
        </li>
      ))}
    </ul>
  <div className="hidden overflow-x-auto sm:block">
    <table className="w-full min-w-[40rem] border-collapse text-sm">
      <caption className="sr-only">Sections that need a person, worst first</caption>
      <thead>
        <tr className="border-b border-border text-left text-xs text-muted">
          <th scope="col" className="py-1.5 pr-3 font-medium">Section</th>
          <th scope="col" className="pr-3 font-medium">Usable for</th>
          <th scope="col" className="pr-3 text-right font-medium">Error</th>
          <th scope="col" className="min-w-[16rem] font-medium">Why</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={`${r.section}|${r.layer}`} className="border-b border-border align-top last:border-b-0">
            <th scope="row" className="py-2 pr-3 text-left font-medium">
              <a href={hrefFor(r)} className="underline-offset-2 hover:underline">{r.section}</a>
            </th>
            <td className="whitespace-nowrap pr-3"><TierBadge tier={r.tier} /></td>
            <td className="num whitespace-nowrap pr-3 text-right">{formatLength(r.residual_um, display)}</td>
            <td className="py-2 text-xs text-muted">
              {r.reasons.map((x) => x.text || REASON_PLAIN[x.code]).join(' ') || 'A person has to look.'}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
  </>
);

export const MethodTable = ({ methods }: { methods: MethodCount[] }) => (
  <div className="overflow-x-auto">
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">Sections by method and tier</caption>
      <thead>
        <tr className="border-b border-border text-left text-xs text-muted">
          <th scope="col" className="py-1.5 pr-2 font-medium">Method</th>
          {TIERS.map((t) => (
            <th key={t} scope="col" className="pr-2 text-right font-medium">{TIER_LOOK[t].short}</th>
          ))}
          <th scope="col" className="text-right font-medium">All</th>
        </tr>
      </thead>
      <tbody>
        {methods.map((m) => (
          <tr key={m.method} className="border-b border-border last:border-b-0">
            <th scope="row" className="py-2 pr-2 text-left font-medium">{m.method}</th>
            {TIERS.map((t) => (
              <td key={t} className="num pr-2 text-right">{m.byTier[t] || <span className="text-subtle">0</span>}</td>
            ))}
            <td className="num text-right font-semibold">{m.n}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);
