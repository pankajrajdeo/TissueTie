import type { SectionRow, Tier } from '../api/types';

export const row = (
  section: string,
  tier: Tier,
  residual: number | null,
  over: Partial<SectionRow> = {}
): SectionRow => ({
  section,
  layer: 'spots',
  subject: null,
  group: 'set-a',
  unit: 'spot',
  platform: 'visium',
  n_points: 100,
  tier,
  residual_um: residual,
  fitted_um: residual,
  proposer: 'image_features',
  proposer_label: 'Matched image features',
  source: 'proposed',
  kind: 'affine',
  status: tier === 'pending' || tier === 'region_level' ? 'needs_review' : 'verified',
  reasons: [],
  reason: null,
  next_steps: [],
  proposed_unverified: false,
  thumbnail: null,
  changed_at: null,
  has_residual_map: false,
  ...over
});
