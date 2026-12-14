import type { Quality } from '../api/types';

const VerifiedNotes = ({ quality }: { quality: Quality }) => {
  if (!quality.verified && !quality.not_verified) return null;
  return (
    <dl className="m-0 flex flex-col gap-2">
      {quality.verified ? (
        <div className="flex flex-col gap-0.5">
          <dt className="text-xs font-medium text-muted">What this tier verifies</dt>
          <dd className="m-0 text-xs">{quality.verified}</dd>
        </div>
      ) : null}
      {quality.not_verified ? (
        <div className="flex flex-col gap-0.5">
          <dt className="text-xs font-medium text-muted">What it does not verify</dt>
          <dd className="m-0 text-xs">{quality.not_verified}</dd>
        </div>
      ) : null}
    </dl>
  );
};

export default VerifiedNotes;
