import type { Measurement, SectionDetail, Tier } from '../api/types';
import { type Display, formatCount, formatLength } from '../utils/format';
import { TIER_LOOK, tierUse } from '../utils/tiers';
import { needsPerson } from '../utils/queue';
import { reasonLines } from '../utils/quality';
import CoverageChecks from './CoverageChecks';
import ErrorNumbers from './ErrorNumbers';
import PlacementChecks from './PlacementChecks';
import TierBadge from './TierBadge';
import VerifiedNotes from './VerifiedNotes';
import Notice from './ui/Notice';
import { Spinner } from './ui/Progress';

interface Props {
  detail: SectionDetail;
  measure: Measurement | null;
  measuring: boolean;
  changed: boolean;
  display: Display;
}

const Figure = ({ label, value }: { label: string; value: string }) => (
  <div>
    <dt className="text-xs text-muted">{label}</dt>
    <dd className="num m-0 text-sm font-semibold">{value}</dd>
  </div>
);

const Block = ({
  title,
  tier,
  unseen,
  fitted,
  note,
  display,
  live
}: {
  title: string;
  tier: Tier;
  unseen: number | null;
  fitted: number | null;
  note?: string | null;
  display: Display;
  live?: boolean;
}) => (
  <div
    className="flex flex-col gap-2 border-b border-border pb-3"
    data-live={live ? '' : undefined}
  >
    <div className="flex items-center justify-between gap-2">
      <h3 className="m-0 text-xs font-medium text-muted">{title}</h3>
      <TierBadge tier={tier} />
    </div>
    <dl className="m-0 grid grid-cols-2 gap-3">
      <Figure label="Error on unseen tissue" value={formatLength(unseen, display)} />
      <Figure label="Error on fitted tissue" value={formatLength(fitted, display)} />
    </dl>
    {note ? <p className="m-0 text-xs text-muted">{note}</p> : null}
  </div>
);

const MeasureCard = ({ detail, measure, measuring, changed, display }: Props) => {
  const reasons = reasonLines(detail, detail.quality);
  return (
    <div className="flex flex-col gap-2" aria-live="polite">
      <Block
        title="Stored alignment"
        tier={detail.tier}
        unseen={detail.residual.unseen_um}
        fitted={detail.residual.fitted_um}
        display={display}
        note={
          detail.residual.unseen_um === null
            ? 'Not measured, so this section is not usable yet.'
            : `${formatCount(detail.residual.n_unseen, display)} matches on tissue the fit did not see, ${detail.residual.basis}.`
        }
      />
      {!changed && reasons.length ? (
        <Notice tone={needsPerson(detail) ? 'warn' : 'info'}>
          {needsPerson(detail) ? (
            <p className="m-0 font-medium">Why a person is asked to look</p>
          ) : null}
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {reasons.map((r) => (
              <li key={r} className="first-letter:uppercase">
              {r}
            </li>
            ))}
          </ul>
        </Notice>
      ) : null}
      {!changed && detail.quality ? (
        <ErrorNumbers quality={detail.quality} display={display} mode="headline" />
      ) : null}
      {!changed && detail.quality ? <CoverageChecks quality={detail.quality} part="main" /> : null}
      {!changed && detail.quality ? (
        <details
          key={`${detail.section}/${detail.layer}`}
          open={needsPerson(detail)}
          className="border-t border-border pt-2"
        >
          <summary className="cursor-pointer select-none text-xs font-medium text-muted">
            How to read these numbers
          </summary>
          <div className="mt-3 flex flex-col gap-3">
            <ErrorNumbers quality={detail.quality} display={display} mode="detail" />
            <CoverageChecks quality={detail.quality} part="extra" />
            <VerifiedNotes quality={detail.quality} />
            <PlacementChecks quality={detail.quality} />
            <p className="m-0 text-xs text-muted">{tierUse(detail.tier, detail.limits)}</p>
          </div>
        </details>
      ) : null}
      {changed ? (
        measuring && !measure ? (
          <div className="border-b border-border pb-3">
            <Spinner label="Measuring your change" />
          </div>
        ) : measure ? (
          <Block
            live
            title={measuring ? 'With your change (updating)' : 'With your change'}
            tier={measure.tier}
            unseen={measure.residual_um}
            fitted={measure.fitted_um}
            display={display}
            note={
              measure.measured
                ? `${formatCount(measure.n_unseen, display)} unseen matches.${measure.landmark_fit_um !== null ? ` Your pairs agree with each other to ${formatLength(measure.landmark_fit_um, display)}.` : ''} If you save, it would be ${TIER_LOOK[measure.tier].label.toLowerCase()}.`
                : (measure.reason ?? 'This correction could not be measured.')
            }
          />
        ) : null
      ) : null}
      {changed ? (
        <p className="m-0 text-xs text-muted">
          A correction is measured, not trusted: it earns a tier only if its error on unseen tissue
          is under the limit. {measure?.measured ? tierUse(measure.tier, detail.limits) : ''}
        </p>
      ) : detail.quality ? null : (
        <p className="m-0 text-xs text-muted">{tierUse(detail.tier, detail.limits)}</p>
      )}
    </div>
  );
};

export default MeasureCard;
