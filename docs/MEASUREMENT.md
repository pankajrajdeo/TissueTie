# What the measurement measures, and where every threshold comes from

Written 10 and 11 December 2026 with the corrected measurement. Code: `src/tissuetie/offsets.py` (the per-window offset and
the bootstrap), `align.py` (windows, sections, tiers, search, keep rule), `keypoints.py` (image-keypoint route),
`propose/nucleus_density.py` (windows and their three roles). Calibration: `benchmarks/calibration/simulate.py` and the other scripts of `benchmarks/calibration/`. A review of the backend led to it.

## The statistic

1. The slide is cut into 160 um windows on a checkerboard. Colour 0 is FIT (candidates are fitted there; half of the
   windows). Colour 1 is split into SELECT (candidates are ranked and kept or dropped there; a quarter) and REPORT (the
   published number and tier come from there alone; a quarter) by `(u + v // 2) % 2` with `u = (cx + cy - 1) // 2` and
   `v = (cx - cy - 1) // 2`, a pattern that every row and every column of windows meets in all three sets, so no set is a
   band of the section (a split by row parity was a set of stripes). The three sets are disjoint and the same in every
   process (`propose/nucleus_density.in_part`). A frame that is only re-measured (a stored fit, a
   user's correction) is measured on REPORT windows when it was fitted, on all windows when it was supplied and never fitted;
   `measurement.windows` says which.
   The geometry is locked before REPORT is read. The search, the choice between a supplied start and a proposal, the
   acceptance of a polish and the elastic decision read FIT and SELECT windows only; the record they leave is then read once
   on REPORT, and a failed audit there lowers the tier and never switches the geometry. `tissuetie check` on a stored fit
   reads REPORT windows only when the record says it was fitted by the tool (`start_source` fit) and prints that independence
   is unknown when it does not. The image-keypoint route counts its SELECT null per subset of matches. Without a multiplicity control the paired
   SELECT comparisons replaced an equally good start often: `benchmarks/calibration/null_replacement.py` measured 0.065 with one
   candidate, 0.135 with two, 0.1425 with three, 0.1575 with four and 0.20 with eight (400 simulated sections each). Item 6 gives the control now in force (the bound at 0.05 divided by the number
   of rivals) and the rates it leaves. A replacement among equally good placements moves the section by noise, not by a margin.
2. Per window: the signed median offset vector between the layer's landmarks and the H&E nuclei (peak of the summed density
   cross-correlation with a sub-pixel parabola, then the median vector of mutual nearest neighbours with the gate widened
   through 4, 8, 12 um until the matched share stands above 8 copies of the layer shifted by 2.5 gates). A window has one of
   three states. Measured: an offset exists. Inconclusive: the best and second-best separated peaks are within 0.8 of each
   other (ambiguous), or no gate agrees beyond the displaced copies; it has no offset and the record makes no claim about it.
   Not measurable: too few landmarks or nuclei even after growing over neighbouring sparse windows of the same set up to 4
   sides. A window fails a level only when it has an offset and the offset is over the limit. Centroids are in pixel-edge
   coordinates.
2a. Neighbour test (one pass; the standard post-processing of windowed displacement fields, the normalised median test of
   Westerweel and Scarano 2005, Experiments in Fluids 39:1096). Deformation and an affine error are smooth over a few hundred
   um, so an isolated large offset is a wrong peak. For every measured pool (a window or a pool of sparse windows) the median
   offset of the other measured pools of the same window set within 720 um of its centre (at least 3) is taken, and the larger
   over the two components of |own - median| / (median absolute deviation of the neighbours + 0.5 um) is its normalised
   residual; above 2 it is suspect. Each suspect pool, and each inconclusive pool, is then tested against one pre-stated
   hypothesis, "the offset is the median of the neighbours that were not suspect": the offset is refined from there at the
   narrowest gate (4 um) under the same agreement rule against the displaced copies. If it agrees, the window is measured at
   the refined offset and flagged `resolved_by_neighbours`; if not it is inconclusive. There is no iteration. The neighbours
   are taken inside the same window set, so a REPORT number never uses FIT or SELECT windows (the test fits nothing, so
   using another set would also be allowed; it is not done). A block that moved together keeps its offsets when its own
   neighbours agree; at the edge of a small block the windows whose neighbours are mostly outside it are tested at the
   neighbours' offset, fail, and become inconclusive, which lowers coverage and never raises the passed share.
3. Per section: `covered_share` is measured windows over windows with enough landmarks (measured plus inconclusive);
   inconclusive windows lower coverage and never the pass share. `passed_share` at a limit is, over measured windows, the
   share within it. The primary number, `registration_error_um`, is the observed median and observed 90th percentile of the
   measured windows' offset lengths, with a block bootstrap (4 x 4 window blocks, 200 resamples) for the interval, whose ends are the 2.5th and 97.5th percentiles of the resampled statistic (a central 95 percent interval; the one-sided bounds of the keep rule and the nucleus bar use the 95th and 5th percentiles),
   and the inconclusive share is stated beside it; no censored 40 um is ever shown as an error. The tier needs
   `passed_share >= 0.9` at the limit (observed p90 <= limit is the same statement as passed_share >= 0.9), at least 3
   measured windows, a raw `covered_share >= 0.75` and no connected region of unread windows larger than 0.15 of the
   section (the unread-area rule below). Otherwise the section is pending and the reason names each failed condition with
   its value.
3a. Unread-area rule. Windows of all three sets are laid on one grid; an unread window is an inconclusive one (it has enough
   landmarks and no offset). `largest_unread_share` is the largest 8-connected group of unread windows over all pools as a
   share of the windows with enough landmarks; the tier needs it at most `unread_share_max = 0.15`, and a raw covered
   minimum of `window_covered_share_min = 0.75`. The record carries `largest_unread_share`, `largest_unread_windows` and
   `unread_share_all_pools` beside `covered_share`. It replaced a single covered minimum of 0.87 that refused 22 of 43
   measured stored sections for natural, scattered low coverage which a displaced block does not resemble: a displaced
   block is one connected region, scattered unread windows are not. Choice (nine real Xenium sections, 9 base frames and 45
   trials of a 100 um block, 45 of a 15 um block, 18 null layers; `benchmarks/calibration/coverage_rules.py`):
   among the sections that keep a tier the largest base value is 0.104 (VUILD106MA, tissue tier), the smallest planted
   100 um block 0.159 (5th percentile 0.180, median 0.229) and the smallest null layer 0.776. The margin between the two
   is 0.055; `c = 0.15` is 0.046 above the largest kept base and 0.009 below the smallest planted block. That is under
   0.03 on the block side: it is not a safe margin, it rests on nine sections and 45 trials, and a 100 um displaced block
   that happens to be smaller than 0.15 of the section would pass this rule. The minimum `m = 0.75` was raised from 0.5
   because displaced windows scattered through a section (many small groups) passed at 0.5; it is a raw share and sets
   what a block of the planted size leaves. What the tier does not show: that every region of the section is read. A
   displaced region smaller than 0.15 of the windows read, or a region whose windows are scattered so that no group is
   large, can pass, as can an unread region outside the tissue windows the layer reaches. A section that has a tier says
   its layer agrees with the image where the windows could be read, not everywhere; `largest_unread_share` and
   `covered_share` say how much that is.
3b. Independent estimates and capture. A pool of sparse windows gives one offset that is copied into each of its windows;
   the point statistics (median, 90th percentile, shares) still count windows, that is area, but the minimum for a tier is
   counted in distinct estimates: at least `MIN_WINDOWS` = 3 measured pools in at least `MIN_BLOCKS` = 2 of the 4 x 4 window
   blocks, so one pool of three windows in one block (a zero-width bootstrap interval) is pending. The block's `capture`
   reports three denominators beside `covered_share`: `support_windows` (tissue windows inside the layer's footprint, one
   window beyond an occupied window), `reachable_windows` (windows with enough landmarks and nuclei to be read) and
   `measured_windows`, with the shares between them. The footprint is split into fragments (occupied windows within two
   windows of each other); a fragment holding at least 5 percent of the landmarks is placed when it has tissue in its
   footprint and at least `window_covered_share_min` of its readable windows are measured. `whole_capture` is true for a
   single fragment and when every such fragment is placed, and the tier needs it: a layer with one of two pieces moved off the
   slide is pending, a layer that covers only part of one section is not. The fragment rule is not calibrated on planted
   partial-capture controls; the 5 percent and the two-window gap are the first values written down. The evidence route
   (nucleus or cells) is the nucleus block when it is measured and the cell block otherwise, the same for the tier, the bootstrap and
   the paired comparisons (`align._evidence`).
4. Reported beside it and never used for a tier: the per-nucleus matched distance (`scatter`, which includes detector noise
   and on real Xenium sections sits at a median of about 2.4 um and a p90 of about 4.6 to 5 um for every detector, a floor set
   by how a DAPI nucleus and a haematoxylin blob disagree), the median over 200 um squares of the length of the median offset
   vector (the statistic other tools report, 0.9 to 1.2 um on those sections), and a detector-free cross-check: the
   haematoxylin signal at the layer's nucleus centres over a grid of shifts, with its peak and sharpness; a disagreement over
   2 um is a flag, not a tier.
5. Spot, bin and serial-section layers (image-keypoint route): the same checkerboard on matches the fit did not see, with
   the same three states. A layer point is measured when consensus matches the fit did not see lie within 80 um of it; a
   window of the layer with no such match is inconclusive (no offset, no claim) and lowers `covered_share` only. A window
   fails only when it has matches and their median offset is over the limit. `covered_share` is the share of the layer's
   points that are measured; `passed_share` is, over those, the share whose matches' median residual is within the limit.
   The tier needs `covered_share >= 0.5` and `passed_share >= 0.9` and at least 0.8 of the layer's points on H&E tissue.
   THE TIER OF THIS ROUTE IS AN IMAGE-TO-IMAGE RESULT: it verifies the registration of the H&E image to the layer's own
   image (the reference), not where the layer's points sit in that image; the record's `not_verified` says so in one
   sentence. A layer with no image of its own (no reference image and no correspondences) cannot get a tier by this route:
   only the footprint outline is compared, no tier is set, the record is pending with a reason.
   Reported as cautions on the record (`cautions`, a list of sentences with their values) and setting no tier, and each
   one that fires puts the section in `needs_review` with the code `caution` and its sentences as the reason: a covered share below 0.86 (the
   value the simulated layer calibrated), the outline of the layer against the area the matches cover in the layer's own
   frame (one-sided; limit `FOOTPRINT_PITCH_FACTOR` = 0.35 of the layer's spacing, at least the tissue limit and two raster
   pixels) and the layer's outline against the tissue (no farther outside than the spacing). The reason is that the
   real-Visium calibration (below) could not separate placed-right from displaced layers with any of them. Also checked:
   the scale the frame implies against the declared pixel sizes (flag above 1 percent, refused above 5
   percent unless a pixel size is confirmed; for a warp only the scale of the fitted affine is judged). The tissue-outline
   check counts only outline the layer could have covered: the tissue edge inside the layer's capture extent (the hull of
   its points plus one and a half spacings) and the layer's outline where it lies outside the tissue. A capture area smaller
   than the section puts the layer's outline inside the tissue; that is the capture boundary and is not compared. The share
   of the tissue edge compared is `outline_used_share`; below 0.1 the check is inconclusive, not failed.
6. Keep rule: a candidate that reaches a higher tier than the start on the SELECT windows always replaces it, whatever the
   shares (a start that has no tier cannot be better than a candidate that has). Otherwise a candidate replaces the start when
   its p90 on the SELECT windows is lower by a margin whose paired block-bootstrap lower bound is above zero and it lowers
   neither the passed share nor the covered share (`align.keep_decision` allows no slack; the image-keypoint route's
   `keypoints.beats` allows a covered-share fall of `COVERED_SLACK` = 0.03, two standard errors of a share over about 175
   windows). When either placement leaves more than 10 percent of its measurable windows unread, the gain is taken on the
   windows both read, because the observed 90th percentile is not defined over windows that are unread: a start at 5 um
   covering 80 percent does not lose to a candidate at 20 um covering 96 percent. When an incumbent is compared with K rivals on the
   SELECT windows (`choose_candidate` within a root, the pick against the start, the union comparison, the polish families,
   the keypoint route's best against the start) the paired bootstrap bound is taken at level 0.05 divided by K, K being the
   number of rivals compared in that decision (`offsets.bound_tail`). On the null simulation (40 windows, 400 sections per K, the start and K candidates differing by noise only) the
   false-replacement rate with windows laid out densely (4 blocks), falls from 0.065, 0.135,
   0.143, 0.158, 0.200 (K = 1, 2, 3, 4, 8) to 0.065 to 0.128 over K = 1 to 8: it is not held at 0.05, because a
   percentile bootstrap over 4 blocks cannot reach those tails. With the windows spread over about three times as many blocks
   (as the SELECT windows of a real section are) the rate falls from 0.020, 0.035, 0.068,
   0.080, 0.063, 0.080, 0.105, 0.108 to 0.020, 0.008, 0.013, 0.023, 0.013, 0.020, 0.030, 0.040, all under 0.05. So the 0.05 over K bound holds the false-replacement rate under 0.05 from about 12 blocks, and on a section with 4 blocks it leaves the rate at 0.06 to 0.13 (`benchmarks/calibration/null_replacement.py`, with `--stride 2` for the spread windows). Among candidates none of which reaches a tier, the ranking is: the
   candidates that are eligible (passed share at least 0.9 and covered share at least 0.5) before those that are not, then
   the smaller unseen-match p90, then the tier (before, the tier came first and a candidate that read slightly more of the
   layer outranked one placed better). A supplied start (the frame in the dataset's own files, `start_source = "supplied"`,
   resolved by the entry for a same-section layer with positions and scale-factor files) is replaced only when a candidate
   is measurably better on the same measurement, and an unverified guess (`proposed_unverified`) is never put in its place;
   `proposed_unverified` is made only when no supplied frame exists. Candidates include a translation from the detector-free haematoxylin profile
   (reach 40 um); a per-region profile translation was not built. Which candidate is kept on the window route (nucleus or
   cell centroids), in three rules:
   a. Parsimony. Candidates are taken in the order translation, similarity (a mirror, quarter turn or pixel-size change
      included), affine, warp, and within one order by the error-first score (tier, then eligible, then the smaller observed
      p90 of the windows the candidate read). A candidate replaces the current one only when it lowers the 90th percentile of
      the windows BOTH read by an amount whose paired block-bootstrap lower bound (95 percent, one-sided, 200 resamples of
      blocks of four windows) is above zero, with at least 8 windows in common; reading more windows earns nothing. The one
      exception: a candidate that reads at least a third more of the windows (`READ_MIN` = 1/3) than the current one, which
      is how a wrong orientation is replaced by the right one. The margin is therefore the bootstrap noise of the difference
      on the select windows, not a fixed number of micrometres.
   b. A warp displaces nothing where no measured window supports it: its displacement is scaled by 1 up to 360 um from the
      nearest control (a window shift it was fitted through), falls linearly to 0 at `decay_um` = 720 um (the neighbour
      radius), so far from every measured window the transform is the simpler one it refines. A warp record without
      `decay_um` (all stored before this rule) keeps its old behaviour.
   c. Among candidates none of which reaches a tier, the ranking is the error-first score of rule a, as on the keypoint route
      (before it was covered times passed, which a candidate that read slightly more of an unread area won). When no
      candidate reads a third of the windows, the simplest candidate from the start (a translation) is returned.
   When no candidate reaches a tier the chosen one is returned as the proposed placement, flagged `proposed_unverified`
   in `needs_review`, still pending, with its ranking, and the reason says so. The flag and the sentence "no candidate
   reached a tier" are written only when the REPORT windows also leave the chosen candidate pending (the candidates are
   chosen on the SELECT windows and published on the REPORT windows, so the two can differ); a record that holds a tier
   holds no `pending` or `proposed_unverified` code and no `reason`, and a pending record always holds a `reason`
   (`tests/test_alignment_proposers.py::test_a_record_holds_a_tier_or_a_pending_reason_never_both_and_never_neither`). A
   start that already reaches a tier is never replaced this way.
7. The `reason` of a pending record is one sentence naming each failed condition with its value and what it needs, the one
   furthest from its need first (for example "the passed share is 0.80 and the tissue level needs 0.90").

What this does not show: that the layer's own coordinates are right where the layer has no points; that an origin error below
one spot pitch is absent for a spot layer (the outline resolves about a pitch); that detector noise and a bias shared by both
detectors are separated from registration error; or that a supplied frame fitted on the same nuclei is independent.

## Thresholds: how each was set

"measured" means a number from a script run on data; "simulated" means from `benchmarks/calibration/simulate.py`
(fixed seeds); "chosen" means a decision with no calibration behind it, listed so nobody reads it as more.

| Constant | Value | Origin | Script or file |
| --- | --- | --- | --- |
| `nucleus_residual_um` | 3 | chosen; its false-pass and false-refuse rates are simulated, below | `benchmarks/calibration/simulate.py` |
| `tissue_residual_um` | 28 | chosen (about half a Visium spot); false rates simulated | `benchmarks/calibration/simulate.py` |
| `window_covered_share_min` | 0.75 | raw covered minimum of the unread-area rule (item 3a): chosen with the largest unread region below; a planted 20 percent block displaced by 100 um is refused in 45 of 45 trials with it. The earlier single minimum of 0.87 (a planted block must be refused in 95 percent of trials; simulated Poisson sections and 35 real trials) refused 22 of 43 measured stored sections that a block does not resemble and is replaced | `benchmarks/calibration/coverage_rules.py`, `simulate.py`, `real_sections.py` |
| `unread_share_max` | 0.15 | calibrated on nine real Xenium sections with stratified pools: largest base value among sections that keep a tier 0.104, smallest planted 100 um block 0.159 (5th percentile 0.180), smallest null layer 0.776; the margin is 0.055 and 0.15 lies 0.046 above the first and 0.009 below the second, which is under 0.03 on the block side and not a safe margin | `benchmarks/calibration/coverage_rules.py` |
| `covered_share_min` (image-keypoint route) | 0.5 | a floor, not a calibration: on real Visium sections placed right by hand the covered share is 0.61 to 0.99 (median 0.77 on reporting sets, 0.85 on calibration sets) and displaced layers read the same, so no value separates them (`benchmarks/calibration/spot_real_table.py`); below 0.86 (the simulated layer's value) a caution is written | `benchmarks/calibration/spot_real.py`, `spot_real_table.py`, `keypoints.py` |
| `FOOTPRINT_PITCH_FACTOR` | 0.35 of the layer's spacing (at least the tissue limit and two raster pixels) | chosen on a SIMULATED layer: the factor 0.5 could not resolve a 60 um shift of 100 um spots (the outline gap of a 60 um shift is 25 to 55 um); 0.35 resolves it there. On real Visium sections it is a caution only: of the planted layer-point shifts of 30, 60, 100 and 150 um it flags 15, 20, 48 and 70 percent, and flags 24 percent of the sections that are placed right, so it separates nothing there. The simulated factor stands until another calibration replaces it | `benchmarks/calibration/keypoints.py`, `spot_real_table.py` |
| `OUTLINE_USED_MIN`, `OUTLINE_REACH_PITCHES` | 0.1, 1.5 | chosen: the tissue edge counted is the part inside the hull of the layer's points grown by 1.5 spacings; below 0.1 of the outline used, the check is inconclusive | `tests/test_measurement.py` |
| `passed_share_min` | 0.9 | chosen; equal to the observed p90 criterion; 20 percent of windows off always fails, 10 percent is borderline (simulated) | `benchmarks/calibration/simulate.py` |
| `WINDOW_UM` | 160 | chosen | |
| window roles | checkerboard (FIT 0.5), colour 1 split by a diagonal pattern into SELECT and REPORT (0.25 each); every row and column meets all three | chosen | `propose/nucleus_density.in_part` |
| `SEARCH_UM` | 40 | chosen; the reach of the search; an inconclusive window has no offset and is never shown as 40 um | |
| `NEIGHBOUR_RADIUS_UM`, `NEIGHBOUR_MIN` | 720, 3 | chosen: 2.25 steps of the 320 um spacing of REPORT windows, so a window has up to 12 neighbours | `tests/test_measurement.py` |
| `NEIGHBOUR_THRESHOLD`, `NEIGHBOUR_EPS_UM` | 2, 0.5 | the threshold is the value of Westerweel and Scarano; 0.5 um is the noise floor of a window offset (the per-window offset of aligned real sections has a median near 0.6 um) | |
| `GATES_UM` | 4, 8, 12 | chosen | |
| `NULL_FACTOR`, `NULL_DIRECTIONS`, `MIN_MATCHED_SHARE` | 1.5, 8, 0.1 | chosen; the floor was kept at 0.1 after the detector rebuild (lead's decision), where the stroma and septa false detections make the chance level 0.14 to 0.28 (costs below) | |
| `NULL_STEP_FACTOR`, `NULL_STEP_CAP_UM` | 2.5, 36 | chosen | |
| `MIN_WINDOW_POINTS`, `MIN_WINDOW_MATCHES` | 20, 8 | chosen; the consequence for sparse tissue is simulated | `benchmarks/calibration/simulate.py` |
| `GROW_SIDES` | 4 | chosen (review F6) | `benchmarks/calibration/simulate.py` |
| `PEAK_RATIO_MAX` | 0.8 | simulated: Poisson tissue has a second-peak ratio of at most 0.48 over 5 densities, lattices of 15 to 40 um period are above 0.8 in 91 to 99 percent of windows | `benchmarks/calibration/simulate.py` |
| `PEAK_SEPARATION_UM` | 5 | chosen | |
| `DENSITY_SIGMA_UM` | 2 | chosen | |
| `BLOCK_WINDOWS`, `BOOTSTRAP`, `BOOT_LEVEL` | 4, 200, 0.95 | chosen | |
| `MIN_WINDOWS` | 3 | chosen | |
| nucleus-tier demotion | bootstrap p90 upper bound above the limit gives `marginal` and tissue tier | chosen | |
| `COMPARE_*` | 200 um squares, gate 4, shifted copy 12, at least 30 matches, chance factor 1.33 | chosen to match the statistic other tools report | `benchmarks/components/README.md` |
| `CROSS_CHECK_*` | up to 60 windows, reach 20 um, tolerance 2 um, smoothing 1 um | chosen | |
| `PROFILE_REACH_UM` | 40 | chosen; the real-data evidence that a profile recovers a 25 um start is in the component evaluation (`benchmarks/components/README.md`) | |
| `COARSE_TIE_RATIO`, `COARSE_KEEP`, `COARSE_MIN_KEEP` | 0.98, 8, 2 | chosen; ties are kept and the held-out windows choose | `tests/test_measurement.py` |
| `SCALE_FLAG`, `SCALE_REFUSE` | 0.01, 0.05 | chosen (the brief) | |
| `SHARE_ON_TISSUE_MIN` | 0.8 | chosen; the only footprint-type check that sets a tier; on real Visium sections it flags 0 of 21 placed-right layers, 0 of the shifted layers and 25 to 33 percent of the mirrored ones, so it catches gross faults only (`benchmarks/calibration/spot_real_table.py`) | |
| `COVERED_SLACK`, `RANK_COVERED_MIN` | 0.03, 0.5 | chosen: two standard errors of a share over about 175 windows; used only by the image-keypoint route's `keypoints.beats` (the window route's `keep_decision` allows no fall in covered share); below 0.5 a candidate is not eligible for ranking | `tests/test_alignment_search.py` |
| detector (`FeatureSettings`) | blob 1.5 um, background 10 um, contrast 2.0 robust SD, separation 2.5 um, red minus 0.25 times green optical density | chosen on VUILD78LA, VUHD069 and VUILD102LA by recall and precision against the layer's own nuclei, reported on the other six | `benchmarks/calibration/detector.py`, `inconclusive.py` |
| `COVER_RADIUS_UM`, `COVER_NEIGHBOURS` | 80, 5 | chosen | |
| `WORK_FLOOR_UM` (image features) | 4 um per pixel, never coarser than leaves 1000 pixels on the long side | measured: the 2 um setting failed 17 of 152 planted real pairs, the coarser one none | `benchmarks/components/README.md` |
| `RANSAC_PX`, `RATIO`, `MIN_INLIERS` | 3, 0.8, 30 | chosen (common practice); the 30-inlier bar gave no false pass on 45 null pairs | `benchmarks/components/README.md` |

## Costs and limits of the image detector and of the unread-area rule

The windowed measurement matches the layer's landmarks to nuclei detected in the H&E (`propose/nucleus_density.detect_nuclei`:
a difference-of-Gaussians on red minus 0.25 times green optical density, blob 1.5 um, background 10 um, separation 2.5 um,
2.0 robust SD, every length in um so the pixel size does not enter). It replaced a detector that found about a third of the
nuclei on pale tissue and on 0.5 um per pixel pyramids. The costs, with numbers (`benchmarks/calibration/detector.py`,
`inconclusive.py`):

- Precision against the layer's own nuclei fell to 0.50 to 0.90 and the detector
  fires on stroma and septa: 2,000 to 4,100 detections per mm2 in tissue windows with no layer point. That raises the chance
  level of the matched share (the share expected from unrelated points) to 0.14 to 0.28, so the absolute floor
  `MIN_MATCHED_SHARE` 0.1 is no longer the bar that a window has to clear; the displaced copies in the agreement rule are.
  The floor is unchanged and no test against chance replaced it.
- Recall stays lowest on THD0008 (0.65 detections per layer nucleus) and VUHD095 (0.74).
- The detector was tuned on three sections (VUILD78LA, VUHD069, VUILD102LA) and its recall and the unread-area rule are
  reported on the other six; calibration and reporting sections are kept apart. Stain estimation was tried and measured
  worse, and is not used.
- The spot factor (0.35 of a spacing) comes from a simulated layer until the real-Visium calibration replaces it; the real
  calibration shows the check is a caution only (above).
- The unread-area rule does not show that the unread windows are aligned (what the tier does not show is in item 3a), and its
  margin to a planted 100 um block is 0.009 below `c` (under 0.03).

## The development pair crc_P1 and the ideas taken from other tools (11 December 2026)

`crc_P1` (10x Xenium colorectal, benchmark set `crc_P1`) was used for development of the Xenium image route; P2, P5 and every
other benchmark pair were not opened, run or tuned on. Its landmarks are 10x's eight keypoints, scored with
`benchmarks/comparators/common/score.py`. Scripts: `benchmarks/calibration/crc_development.py` (the packaged command and
the scoring), `crc_match.py` (the image route at several resolutions), `crc_windows.py` (window states under the frame
fitted to the keypoints), `crc_detector.py`, `crc_prepare.py`, `crc_tiff.py`.

Before: the command `tissuetie align ... --reference morphology_focus_0000.ome.tif --reference-um-per-px 0.2125` ended
pending, 8 mm off, covered share 0.0244, 300 to 575 s ("no image features matched between the reference and the H&E");
with 10x's keypoints as `--alignment` the placement was kept near them (0.48 um median) but still pending, covered 0.68.

After (`crc_P1`, one run each, the final transform scored at the eight keypoints): no hint, `nucleus_verified`, 0.73 um
median and 1.36 um 90th percentile (proposer `image_features>nucleus_density`, 423 s); keypoints given with `--alignment`,
`nucleus_verified`, 0.41 and 0.63 um (source `supplied`, 327 s). The keypoint figure is not independent of the file that
supplied it; the tier is, because it comes from H&E windows the fit never used.

The three causes, each with its fail-first test:

1. The reference image was blank. `morphology_focus_0000.ome.tif` is a 4-channel uint16 OME stack (DAPI, boundary, 18S,
   protein) whose channel files other than DAPI are not in the folder; the reader took any 3 or 4 channels for RGB or
   RGBA, the empty fourth channel made the picture transparent and it came out white (1st and 99th percentile 255, share of
   saturated pixels 1.0). The image route had nothing to match, which is the only reason plain SIFT found the placement
   and ours did not. With the nuclear channel (`propose/reference_reader.py`: the channel annotated Nuclear, else named
   DAPI or Hoechst, else the first), the route finds 459 to 812 inliers at the default working resolutions and places the
   section at 3.5 um (search 1200 px, work 3200 px, 6.0 um per pixel) or 2.6 um median (2400 and 4800 px) before any window
   refinement. Resolution, orientation set and keep rule were not the cause. Test: `tests/test_reference_reading.py`; the old
   reader returns a constant 255 image for a 4-channel stack and an RGB made of three channels for 3.
2. The cell layer could not reach the nucleus tier. The command line passed cell centroids only, and cell centroids verify
   the tissue level only. At the right frame the cell route covers 0.673 of the report windows (113 of 346 measurable
   windows inconclusive: "no clear agreement beyond the displaced copies"), below the 0.75 bar; with the nucleus
   centroids of `nucleus_boundaries.parquet` it covers 0.778, passes at 0.85 and 1.66 um and is `nucleus_verified`
   (`propose/nucleus_layer.py`, read beside the cell table; `crc_windows.py`). The 0.03 in the report was the covered share
   of the displaced section, not of the right one. Detector: 70 detections per 160 um window against 217 layer nuclei
   (0.41 per nucleus, recall 0.375, precision 0.82, median of 80 report windows, `crc_detector.py`) in dense epithelium; the
   0.5 um per pixel and the window size were not the limit.
3. A correct supplied frame lost to an unverified guess. An Explorer matrix or keypoints file was a candidate, never the
   start, so the footprint guess replaced it when the supplied frame was not yet measurable. It is now the start with
   source `supplied` (`supplied.supplied_start`), which the search keeps unless a candidate is measurably better, the rule
   the spot route already had. Test: `test_a_supplied_frame_from_keypoints_is_the_start_that_no_unverified_guess_replaces`.

Ideas taken, with their source (our own implementation; no code from any other tool is in the package):

- histoalign (murti-abhishek/histoalign, MIT): the nuclear channel of a fluorescence reference on a log scale from the
  median up (its `dapi_prep`), and that rotation need not be searched because SIFT is rotation invariant and a similarity
  absorbs it, so only the mirror is a hypothesis. The first made no measurable difference on P1 (3.49 against 3.56 um at
  the coarse stage, 2.62 against 2.70 at the finer one) and is kept because the 16-bit range of a DAPI image is wide;
  the second is used in the ambiguity count (orientations that differ by a turn are one hypothesis, where four were
  reported as a tie) and in the search when a reference's pixel size is unknown.
- histoalign's nucleus centroids from the polygon file (`nucleus_boundaries.parquet`) as the layer for the nucleus tier.
- Considered and not taken: its percentile-threshold detector (Gaussian haematoxylin, local maxima above the 60th percentile
  of the window) finds 0.78 detections per layer nucleus against 0.41 for ours with recall 0.54 against 0.375 and precision
  0.63 against 0.82 on the same 80 windows of P1; it is not adopted because the nucleus tier is reached without it and a
  detector change moves every lung number; its per-block mutual-information refinement, because P1 reaches 0.73 um without.
- PHARAOH (research licence): read for the method only; nothing taken.

### A supplied start never costs the placement (11 December 2026)

A supplied frame (Explorer matrix, keypoints file, `--alignment`) is the start and stays unless it has no standing: it is
set aside when it reads fewer than a third of the windows a rival candidate reads, or when a rival reads at least a third more
of the windows and the supplied frame is not measurably better, or (Xenium and cell layers, image reference present) when the
image keypoints held out from every fit place it beyond the tissue limit. The best candidate by the usual order then takes
its place and, with no tier, is proposed unverified; the reason sentence says "the supplied frame was set aside" with the
share of windows each read or the keypoint 90th percentile. Synthetic section, supplied frames rotated and scaled about the
centre (the layer's covered-share bar raised so every candidate is pending): 4 degrees and 4 percent, 10 degrees and
10 percent, a mirror, 1 mm off are all set aside and the chosen candidate is within 0.1 um of the truth; 3 degrees and
3 percent (supplied frame reads 0.54) was kept by the old rule and now is replaced (error 0.0 against no placement).
Tests: `test_a_supplied_frame_that_reads_a_third_of_the_windows_of_a_candidate_is_set_aside`, `..._reads_half_the_windows_does_not_cost_the_placement`
(fails on the previous source), `test_a_supplied_frame_the_image_keypoints_contradict_is_set_aside_with_its_numbers`.
Not run: crc_P2 with a perturbed start (P2 is held out of development).

A pending reason now names why windows were unread (inconclusive count, ambiguous count) and how many suspect or unread
windows the neighbour test left untested. The neighbour test leaves a window untested when fewer than `NEIGHBOUR_MIN` clean
windows lie within `NEIGHBOUR_RADIUS_UM`: with no neighbouring offset there is nothing to try, and trying the window at an
arbitrary offset would be the fit-to-the-answer the test exists to avoid, so leaving it unread is right.

Half pixel in the keypoint route: the conversions are `(pixel + 0.5) * size` on both images and the dihedral warp is applied
in the same pixel-centre convention; a synthetic reference rendered from a known frame at 4 times the image's pixel size comes
back within 0.02 um (offset, flip, turn), at 6 times within 0.17 to 0.31 um, which is match noise (about 0.1 reference pixel)
and not 0.5 pixel. The resized reference's real factor (rounded size over size) is now used instead of the requested one.
No offset was found in the conversions of this route.

### Choice between placements: roots (11 December 2026)

Every candidate has a root, the unrefined placement it was refined from (`start`, `features.similarity`, `features.affine`, each
footprint orientation, an Explorer matrix). Parsimony (translation, similarity, affine, warp; a more flexible candidate
replaces a simpler one only when the lower bound of the paired block bootstrap of the select-window gain on windows both
read is above zero, or it reads a third more of the windows) applies only between refinements of one root. When some candidate
has a tier the order is unchanged. When none has, a root stands for its best member by windows read then observed 90th
percentile; it is eligible when it reads at least max(3, a third of the most any root reads); eligible roots within 10 percent
of the most windows read are tied on reading and the lowest observed 90th percentile wins; when none is eligible the simplest
candidate from the start is kept as before. The reason says which rule chose ("read the most windows", "lowest error among
those that read as many windows", "within that placement the simplest refinement not measurably worse") and never calls a
candidate that carries a warp "the simpler". Cause of the gross failure it fixes (lead's record fields, 14 unseen Xenium sections):
a start that read 2 windows at 43.7 um was proposed over features candidates that read 10 windows at 1.0 to 3.4 um, because
parsimony compared two different placements with fewer than 8 common windows. Fail-first: the same numbers through
`choose_candidate` return the start on the previous source and the features placement now
(`test_a_placement_that_reads_two_windows_does_not_win_by_being_the_start_when_another_reads_ten`,
`test_two_placements_that_read_the_same_windows_are_chosen_by_the_lower_error_not_by_flexibility`). Two earlier tests encoded the
old rule (under a third read: the simplest from the start; a candidate that reads 12 percent more does not replace the start)
and were rewritten to the new one.

### When nothing fits (11 December 2026)

A start frame, supplied or not, is set aside for reading fewer windows only on three grounds: it reads under a third of the windows
the rival reads, the keypoints held out from every fit contradict it (supplied frames only), or the rival reads at least a third more
of the windows and at least `START_RIVAL_COVERED_MIN` = 0.5 of the section (displacing a frame without a measured gain on common
windows needs a rival that reads the majority of the section); a measurably better rival also replaces it. The 0.5 follows from the
other two terms (a start that reads at least a third of the rival's share and a rival that reads a third more of the windows means a
rival reading at least a half), so the constant states the reason and changes no outcome. Until 11 December the rule covered only a
supplied frame, so a section without one (GSE250346 VUILD102MA) always got a proposal other than the start whatever it read; the same
grounds now apply to every start, the record key is `supplied_set_aside` for a supplied start and `start_set_aside` for any other, and
the words are "supplied frame" only when one was supplied and "start frame" otherwise. When no candidate has a tier and the best observed 90th
percentile of any candidate is beyond the tissue limit (28 um) the reason says "No placement fits this section: the best candidate
reads X% of the windows at Y um (90th percentile), beyond the 28 um tissue limit; the placement kept is the lowest error found and
is not verified", and a start that stays says "No candidate fits this section: the best reads X% of the windows at Y um;
the supplied frame stays, unverified" ("start frame" when none was supplied). The search block carries `start_reads` and `proposal_reads` (covered share and observed
90th percentile on the select windows of the start and of the proposal) so a reviewer sees both. Tests: `test_when_nothing_fits_*`, `test_an_unsupplied_start_that_reads_about_as_much_as_every_candidate_stays_and_the_sentence_says_no_candidate_fits`, `test_an_unsupplied_start_that_reads_under_a_third_of_what_a_candidate_reads_is_displaced` (both fail on the previous source).

The union comparison. `keep_decision` compares the two placements on the windows both read, so a start that is right where it
reads and unread elsewhere looks equal to a rival that is right everywhere (GSE250346 VUILD102LA: the rival reads 0.71 of the select
windows at 2.67 um, the start 0.49 at 12.23 um). With no candidate at a tier, a rival that fails `keep_decision` is also compared
over the windows either placement reads (`offsets.union_gain`, `align.union_decision`): a window a placement does not read counts
at 40 um (`SEARCH_UM`, the largest offset a window can report) for both, the statistic is the mean over those windows of the
start's value minus the rival's, under the same paired block bootstrap (blocks of 4 by 4 windows resampled together, 200
repetitions, `BOOT_LEVEL` 0.95), and the rival displaces the start when the lower bound is above zero and the upper bound of the
same difference over the windows both read (at least 8 of them) is not below zero, so a rival that reads more but is worse where
both read does not. The search block records `union_comparison` (lower and upper bounds, the mean, the windows only the start,
only the rival and both read) and the start's `set_aside` cause "the union comparison". No constant was fitted: the cap is the
search range and the level, blocks and repetitions are the ones every other comparison uses. Result on the 75 lung rows (store
`results_u1`, tree with the single start rule and this comparison): VUILD102LA is back at its tissue tier (start 0.49 of the
windows at 12.23 um, rival 0.71 at 2.67 um; 9 windows only the start reads, 26 only the rival, 30 both; mean 13.1 um, lower bound
8.18 um, upper bound over the common windows 6.46 um); VUILD102MA (start 0.31 at 26.2 um, rival 0.32 at 31.6 um) and VUILD91LA
(0.69 at 1.90 um against 0.72 at 2.02 um) keep their start; two rows that kept the start under the read-share grounds alone are
displaced again, VUHD069 (0.43 at 3.74 um against 0.48 at 3.95 um) and VUILD78LA (0.53 at 4.37 um against 0.60 at 3.49 um), both on
the strength of a few windows only the rival reads (2 of 21 and 5 of 36, lower bounds 0.12 and 0.25 um, upper bounds over the
common windows 0.19 and 0.47 um), so the rule is permissive where the start and the rival agree and the rival reads two more
windows; both stay within 1 um of the hand-made transform and pending. Tests: `test_a_candidate_right_everywhere_beats_*`,
`test_a_candidate_that_reads_the_same_share_of_other_windows_*`, `test_a_candidate_that_reads_more_windows_but_is_worse_where_both_read_*`
(statistic) and `test_an_unsupplied_start_that_reads_a_quarter_less_*` with its two controls (search; the first fails without the
comparison). Windows neither placement reads give no bound and no error (`test_a_comparison_over_windows_neither_placement_reads_*`,
found by the 34-cell project of `test_a_new_project_is_aligned_in_a_job`, which failed on the unsupplied-start rule before it).

A warp that moves no cell by as much as the nucleus limit is not preferred over its base when neither reaches a tier. `_within_root`
replaced a simpler candidate by a more flexible one when the paired bootstrap lower bound of the gain on common windows was above
zero, whatever the size of the gain, so a warp whose largest displacement against its base was 1 um could win by a hundredth of
a micrometre on the select windows. With no tier in the pool the warp's recorded `max_displacement_um` (`warp_effect`) must reach
`nucleus_residual_um` (3 um) for it to replace its base; with a tier the rule is unchanged (a tier is the evidence).
`test_a_warp_that_moves_no_cell_beyond_the_nucleus_limit_is_not_preferred_over_its_base_when_neither_reaches_a_tier` fails without it.

### The pixel size of a pyramid level (11 December 2026)

Cause of a scale error of 1.4e-4 to 8e-4 at the coarse levels, found by a both-sides sub-pixel test of the resize rule: a level
was given the pixel size `um_per_px * W0 / Wk`. A level that is a whole-number reduction of level 0 (halved with a cropped or
padded last pixel: 70534 px at level 0, 17634 at level 2, 4409 at level 4 on the 10x H&E file of `crc_P1`) has exactly the pixel
size `um_per_px * r`; the ratio of the sizes is 15.9977 at level 4 and 31.988 at level 5 against 16 and 32, so every coarse read
(tissue mask, the 6 um per pixel view the image features are matched on) was stretched by that factor. Rule now
(`Pyramid.level_um_per_px_xy`): if there is an integer r with |W0 - r Wk| < r and |H0 - r Hk| < r the level is exactly r on both
axes; otherwise it is W0 / Wk and H0 / Hk on each axis, never their mean. Direct measurement on the vendor file (a 10x-written
pyramid, not ours; `benchmarks/calibration/level_convention.py`, 512 px crop of level k near the tissue's origin corner and
near its far corner against the matching region of level 0 reduced by each rule, sub-pixel phase correlation, residual shift
in level pixels, x and y):

| level | r | W0 / Wk | whole-number rule, near | whole-number rule, far | ratio rule, near | ratio rule, far |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 4 | 3.99989 | 0.005, -0.002 | 0.002, 0.005 | 0.202, 0.013 | 0.592, 0.183 |
| 3 | 8 | 7.99977 | 0.006, -0.015 | -0.001, 0.008 | 0.109, -0.011 | 0.176, 0.088 |
| 4 | 16 | 15.99773 | -0.001, 0.002 | -0.003, -0.002 | 0.050, 0.054 | 0.601, 0.051 |
| 5 | 32 | 31.98821 | -0.006, 0.003 | -0.008, 0.008 | 0.265, 0.033 | 0.441, 0.038 |

The vendor file follows the whole-number reduction to 0.015 level pixel; the ratio rule is off by 0.2 to 0.6 level pixel at the far
crop. Effect on the development pair (no polish, same code otherwise): independent p50 and p90 of 1.19 and 3.20 um at `76f41ae`
became 0.93 and 2.44 um and the tier returned to `nucleus_verified`; on `Zenodo-14620362` LC1 the distance of the placement to the
hand-made one fell from 1.78 um (scale ratio 0.9997) to 0.04 um (1.000005), which was the constant offset first read as a hires
convention. Readers that take a level's downsample from the ratio of the level sizes carry this error at coarse levels:
OpenSlide's documentation of `openslide_get_level_downsample` says only "the downsampling factor of a given level" and does not
define it; its source (`src/openslide.c`, `openslide_open`) sets it, when the format backend has not, to the mean of
`level0_width / level_width` and `level0_height / level_height`, which for this file is 15.9986 against 16 at level 4. Fail-first:
`test_blobs_found_in_the_he_view_map_back_to_their_micrometre_centres_by_the_per_axis_size_only` (0.85 working pixel before, under
0.12 after) and `test_a_level_that_is_a_whole_number_reduction_has_that_pixel_size_and_any_other_the_size_ratio_per_axis`.

### The reference resize: exact per-axis factors (11 December 2026)

The reference image is resized to the working resolution with `round(W f)` pixels, so the factor that was applied is
`round(W f) / W` on x and `round(H f) / H` on y, not f; mapping matches back with the nominal f misplaced a point by up to half a
working pixel at the far edge (about 2 um at the coarse stage). `image_features._one` maps with the per-axis factor of the unturned
resized image; the H&E view already used `w / round(w / work)`. Test: `test_blobs_found_in_a_turned_and_resized_reference_map_back_to_their_centres_by_the_exact_factor_only`
(1237 x 911 reference, 30 Gaussian blobs of sigma 3 px at known sub-pixel centres including one at the far corner, a factor with
W f = 742.49, all eight orientations; the exact rule holds every blob under 0.06 resized pixel, the nominal rule is above 0.3 at the
far corner).

### The polish: a last fit from the window offsets (11 December 2026)

After the search, `polish.polish` fits a correction to the sub-micrometre offsets of every measured window of the fit pool (hundreds
on a section, weighted by the matched landmarks), as a translation, a similarity and an affine from the same rows (iteratively
reweighted least squares with Huber weights, scale 1.4826 MAD, k = 1.345), measures each on the select windows and keeps the
simplest one whose paired block bootstrap gain on the windows both read has a lower bound above zero (the parsimony rule of the
search); at most two rounds, stopping when the correction moves no point of the tissue box by 0.1 um; the tier is published on
the report windows only. The block `polish` in the section's evidence reports the root's and the polished transform's rotation,
scale, singular values, anisotropy and shear, the rounds (family, fit windows, lower bound of the gain, largest displacement of the
tissue box) and the median and 90th percentile of the offset length on the select windows before and after. On `crc_P1`: affine
accepted from 551 windows (gain lower bound 1.22 um, displacement 10.1 um), select offsets median 0.92 to 0.26 um and p90 2.03 to
0.51 um over 279 and 280 windows; the final linear part has singular values 0.999958 and 0.99922 (anisotropy 1.00074) against
1.000088 and 0.999305 (1.00078) of the affine fitted to 10x's eight keypoints. Independent score (60 fixed windows, H&E nuclei
from a segmenter no tool uses, `benchmarks/comparators/common/indep_score.py`; 47 of 60 windows read): p50 / p90 0.43 / 0.65 um
with the polish, 0.93 / 2.44 without; at the eight keypoints 0.475 / 0.85 and 0.83 / 1.57 um. The result is identical with
`--threads 1` and `--threads 8`. A perfect start is left alone (`test_a_perfect_start_is_left_unchanged_by_the_polish`); two roots a
hundredth of a degree and 0.02 percent apart polish to the same placement
(`test_two_roots_that_differ_by_a_hundredth_of_a_degree_polish_to_the_same_placement`). Ideas taken, our own implementation:
histoalign (murti-abhishek/histoalign, MIT): a final refinement of the registration from local block-wise shifts rather than a
single global fit; Huber, P. J. (1964), Ann. Math. Stat. 35: robust M-estimation of the location of the offsets.

### Crowded tissue: why windows were unread, and the retest ladder (11 December 2026)

On `crc_P1` (development pair; 351 report windows in thirds of the layer's nuclei per window: 117, 118, 116 windows, medians 86, 226
and 309 layer nuclei) the first read left 2, 20 and 55 windows without an agreeing offset ("No clear agreement"; `crc/b1_c1`,
`benchmarks/calibration/crc_b1_table.py`). Which of the four causes: (i) a detector that misses nuclei in dense tissue, (ii) a
gate that is too tight for landmarks that sit closer than the gate, (iii) a true misplacement, (iv) code. The measurable
quantities that separate them: the detector's recall against the Xenium nucleus centroids (0.633, 0.275 and 0.223 of the layer's
nuclei have a detection within 3 um in the three thirds, with precision 0.757, 0.786 and 0.872: (i) in the dense thirds, because
the single-scale detector's threshold is set from each window's own robust noise, which a window full of nuclei raises);
the match gate against the landmarks' own spacing (a fixed 4 um first gate matches nuclei of a dense window by chance at a rate
that hides the real matches: (ii), which the spacing ladder below reads for 1, 5 and 19 windows of the three thirds); and the offsets the windows give once read (the
windows the retest reads report 0.81 to 1.14 um at the median in the dense thirds, the same as the windows read the first time,
so they are not displaced blocks: (iii) is refuted for them, and the block trials below still refuse planted displacements).

Detector decision. A scale-space detector (scale-normalised Laplacian of Gaussian at 1.5, 2.5 and 3.5 um, a robust z per scale
against the section's own noise floor, the first quartile of the per-scale median absolute deviation over at most 64 lattice
windows, capped at 1.5 times that floor, maxima over position and scale with non-maximum suppression; `detect_nuclei_multiscale`,
`stain.FeatureSettings.scales_um`, `noise_cap`) was tried as the detector everywhere on `crc_P1` under the rule fixed before the
run: replace the single-scale detector everywhere only if the top third reaches recall 0.55 and precision 0.70 and the low and
middle thirds precision 0.73 and 0.76 with recall not lower. The best setting for the top third (z 3.0, `crc/b1_gridz`) reached
recall 0.648 and precision 0.76 there and precision 0.609 and 0.61 in the low and middle thirds (recall 0.793, 0.581); the
settings that held the low third's precision (z 5 and 6: 0.753 and 0.785) fell to recall 0.488 and 0.399 in the top third and to
precision 0.69 and 0.72 in the middle one. No setting met the rule, so the multi-scale detector is used only as the last rung
of a retest.

The retest. After the first read (unchanged) every pool without an agreeing offset is read again under the same agreement rule
(real matches at least 1.5 times those of displaced copies, share above the displaced copies' by 0.1, at least 8 matches), first
with the gate ladder that follows the landmarks' own spacing (`offsets.gates_for`: the first gate is 0.3 of the median
nearest-neighbour distance, clipped to 1 to 4 um, then twice and three times that; only where it differs from the first read's),
then with the multi-scale detector, and a pool the first read measured is never read again. The window records carry the
`method` of each reading (`first_read`, `gate_ladder`, `multi_scale`, `neighbour_median`) and the section block
`n_read_by_method`. On `crc_P1` the windows without agreement fell from 2, 20 and 55 to 1, 3 and 8 (`crc/b1_g3`; read by the
ladder 1, 5 and 19, by the multi-scale rung 0, 11 and 28; median offsets of the rung-read windows 0.84, 1.07, 1.14 um (ladder)
and 0.58 and 0.97 um (multi-scale) against 0.87, 0.88 and 0.81 um of the first read). The second image pair (a second
reference raster for the remaining windows) is not built: it needs the reference image in `measure` and waits for the next
outcomes of the scored sections.

Displaced-copy control of every rung (`benchmarks/calibration/crc_rung_control.py`, `crc/rung_control`, only `crc_P1`). The
chosen placement of `crc_P1` is moved rigidly by 12 and by 25 um along x and along y and the 351 to 356 report windows are read
again. A reading counts as the planted displacement when its offset is within 2 um of minus the displacement, as false in place
when its offset is under 2 um:

| displacement | rung | read | share of the windows | within 2 um of the displacement | false in place |
| --- | --- | --- | --- | --- | --- |
| none (baseline) | first read, ladder, multi-scale | 271, 22, 41 | 0.772, 0.063, 0.117 | (offsets under 2 um) | |
| 12 um x | first read, ladder, multi-scale | 278, 18, 35 | 0.790, 0.051, 0.099 | 278, 18, 35 | 0, 0, 0 |
| 12 um y | first read, ladder, multi-scale | 273, 20, 37 | 0.778, 0.057, 0.105 | 273, 20, 37 | 0, 0, 0 |
| 25 um x | first read, ladder, multi-scale | 281, 13, 40 | 0.789, 0.037, 0.112 | 281, 13, 40 | 0, 0, 0 |
| 25 um y | first read, ladder, multi-scale | 282, 14, 38 | 0.803, 0.040, 0.108 | 282, 14, 38 | 0, 0, 0 |

Every reading of every rung at both displacements reports the planted displacement and none reports an offset under 2 um (limit
2 percent of the windows), so no rung's agreement factor was tightened. The neighbours' median read no window on `crc_P1`. What
the control does not show: it displaces one section rigidly, the planted blocks and nulls of the section tables carry the other
displacement shapes.

P1 with the ladder (`crc/b1p1`): independent p50 and p90 0.432 and 0.657 um (47 of 60 windows read; 0.43 and 0.65 before the
ladder), at the eight keypoints 0.477 and 0.858 um, nucleus-verified, 121.7 s, peak 4.09 GB at 8 cores on a shared node.

### The density proposer (11 December 2026; written, tested and not registered: `propose/density.REGISTERED` is False)

`propose/density.py` places a layer on an H&E with no image features and no start, for sections whose only shared structure is
where the nuclei are dense. Inputs: the H&E's haematoxylin optical density and the layer's nucleus count map, each with a support
mask (the tissue mask; the layer's occupied cells closed at 64 um with holes filled), at 32 um per pixel. The search covers both
mirror states, rotations 0 to 355 degrees in 5 degree steps and scales 0.90, 1.00 and 1.10 (432 poses), and the linear parts of
the start and of the identity frame, each with every translation, by masked normalised cross-correlation in the Fourier domain
(Padfield, D., "Masked object registration in the Fourier domain", IEEE Transactions on Image Processing 21(5), 2012, 2706 to
2718; implemented here with `scipy.fft`, not imported from `scikit-image`, which is not a dependency). A translation counts only
when the overlap is at least 30 percent of the smaller support. The best `COARSE_KEEP` (6) poses that differ by more than 15
degrees, the mirror state or 96 um are kept, and a pose is a candidate only when its correlation exceeds `NULL_FACTOR` (1.3) times
the chance level: the mean over three draws of the best correlation, over every third rotation (15 degree steps, both mirror
states, three scales), of a layer with the same number of cells drawn over the layer's own support from a density with the layer's
spectrum and random phases. A plain shuffle was tried first and rejected: on a structured layer it understates chance (cells
scattered uniformly reach 0.17 on crc_P1; a layer with the layer's own spectrum and random phases reaches 0.55 to 0.62). Each
kept pose is refined at 8 um per pixel: rotation, then scale, then rotation again (plus or minus 3 degrees in 0.5 degree steps,
plus or minus 0.03 in 0.01 steps), the translation by masked normalised correlation at every shift within 6 pixels, evaluated on
12,000 points drawn from the layer's support (Gaussian density of 16 um) rather than by an FFT over the section, which would
need about 1.3 GB at 8 threads. The candidates (`density.similarity`, `density_2.similarity`, ...) are measured by the windows like
any other; the correlation never sets a tier. `density.candidates` also takes a weight per layer point, used in the coarse
density, the fine density and the phase-randomised null. On the Visium HD development pair (`hd_Human_Colon_Cancer_P1`, the
8 um bins of the array grid weighted by their total counts, 433 poses) the best coarse correlation was 0.744 against a chance
level of 0.627, below the 1.3 times chance a candidate needs (0.815), so no candidate was proposed; at the vendor placement the
same correlation was 0.620, below the best wrong pose. The counts density carries a signal near the right place but does not
separate it from wrong poses on this section, one dataset, and the route stays unregistered (`benchmarks/calibration/hd_density_proposer.py`). Nothing in
the reader, the entry point or the workflow reads a count matrix.

Test bed (`benchmarks/calibration/crc_density.py`, `crc/b5p1`; crc_P1 with the features root disabled by giving no reference
image): the layer is planted, the H&E is cropped to the top left 70 percent in each direction, and the python entry point
runs. Unplanted, a flip, a 200 degree turn with a flip, a 400 um shift, scales 1.1 and 0.9, and the 70 percent crop were
recovered to nucleus_verified at 0.47 to 0.52 um median at 10x's eight keypoints. A 30 degree turn, a 135 degree turn and the
cropped image with a 30 degree turn were not: the best correlation (0.822, 0.822 and 0.828) did not exceed 1.3 times the
chance level of that run (0.672, 0.648 and 0.696). The chance level varies by plus or minus 0.05 between draws sets, and 1.3
was chosen on the calibration of `crc/b5null` (the real layer 1.53 times its chance, layers that cannot match 0.92 to 1.05), so
the factor is too tight for rotations the null search happens to favour: more draws, or a lower factor, is the open choice. Cost
on crc_P1 at 8 threads: 7.5 to 8.5 s for the coarse stage (including the null) and 1.9 s for the refinement. Null layers (cells
scattered over the support; a layer drawn with the layer's spectrum and random phases): no candidate. 75 lung rows with the
proposer registered (`results_b5f`): 64 tissue-verified and 11 pending, 71 within 5 um, as before. Not yet run with it
registered: the 44 stored sections and the planted tests.

Lung guard: see the development log, not distributed, for the 75 rows (all and independent), the 44 stored sections and the planted tests after
these changes.

## Calibration summary

Command: `python benchmarks/calibration/simulate.py --reps 40 --workers 16` (seed 20261210; each repetition has its own
seed). A section is a 2.56 mm square of Poisson nuclei seen by two detectors, each missing a share and adding Gaussian
centroid noise per axis (sigma 0.5, 1, 1.5 or 2 um per side; 1.5 gives a per-nucleus p90 near 4.6 um ungated, the real-data
floor), the layer displaced by one vector of the stated length (or unrelated), measured on REPORT windows with the package's
own `window_records`, `section_block` and `tier`. 480 cells of density (500 to 8000 per mm2), misses (10, 30, 50 percent),
noise and true shift (0, 1, 2, 3, 5, 10, 30 um, unrelated). The "false-pass" of the nucleus tier is the share of sections
with a true shift of 5 um or more that reach it; the "false-refuse" is the share with a true shift of 2 um or less that
do not.

Nucleus tier, density at least 1000 per mm2, miss at most 30 percent (share of sections reaching it):

| per-side noise um | true 0 | 1 | 2 | 3 | 5 | 10 | 30 | unrelated |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.5 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| 1.0 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| 1.5 | 1.00 | 1.00 | 0.79 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| 2.0 | 0.98 | 0.84 | 0.26 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

- False-pass: 0 of every cell with a true shift of 3 um or more (a displacement of 3 or 5 um is never nucleus level), and
  the tissue tier never passes at 30 um (2 um beyond its limit) or unrelated. With 40 repetitions per cell the upper 95 percent bound per cell is
  about 7 percent; pooled over the realistic cells it is far lower. It is below the 5 percent line.
- False-refuse at true 0 and 1 um: 0 at noise up to 1.5 um. At a true 2 um it is 0 (noise up to 1.0), 21 percent at 1.5 um
  (9 percent at 2000 per mm2 and above) and 74 percent at 2.0 um. This is the window estimator's own noise: the observed p90
  over windows of an offset length is inflated by each window's estimation error, so a true 2 um shift is already
  close to the limit at noise 1.5 and density 1000 to 2000 (79 percent pass, against 0 percent at 3 um). Over all realistic cells with noise up to 1.5 um the
  pooled false-refuse of true shifts 0, 1 and 2 is 2.4 percent; at noise 1.5 alone it is 7.0 percent, above the 20 percent
  line only for a true 2 um shift at density below 2000 per mm2.
- The 3 um limit separates a true 0 from a true 3 um displacement at every realistic setting (pass rate 1.00 against 0.00),
  and 5 um never passes. It does not separate 2 from 3 um at 1.5 um noise and densities below 2000 per mm2. The corrected
  proposal, for the lead to decide: at densities below 2000 per mm2 pool 2 x 2 windows (320 um) before measuring, which
  halves the estimator variance, or accept that the 3 um tier means a true systematic shift of about 2 um or less there. I
  did not change the limit.
- Misses and density: at a miss of 50 percent and 500 per mm2 only 66 percent of windows are measurable
  (`mean_covered_share`), and the true-0 pass rate falls to 0.87 at 50 percent misses over all densities.
- Partial misalignment (`benchmarks/calibration/simulate.py`, windows 40 um off): 0 percent off passes, 20 to 70 percent never pass at any of
  1000, 2000 and 4000 per mm2; 10 percent off passes 40 to 72 percent of sections, which is the 0.9 line itself.
- Sparse tissue (`simulate.py`): covered share 0.18 at 200 per mm2 (pending), 0.63 at 300 (92 percent reach the tier),
  0.93 at 500 and above.
- Second-peak ratio (`simulate.py`): see the table row above.

Planted tests on real sections (`benchmarks/calibration/real_sections_table.py`, from the output of
`real_sections.py`; nine stored LungChat sections read through LungChat's adapters; the store is never written; base frames
are those the first dry run chose; detector as rebuilt, stratified pools, unread-area rule with m = 0.75 and c = 0.15):

- Global shift of the layer by 0, 3, 5, 10 and 25 um: the median offset moves by the planted amount within 0.21 um on all
  nine sections (largest deviations: 0.21 VUILD102MA, 0.11 THD0011, 0.10 VUHD090, 0.08 TILD113LA, at most 0.06 on the rest).
  At 0 um six sections keep the nucleus tier (THD0011, TILD049MA, TILD080LA, VUHD090, VUILD105MA1, VUILD96MA), two the
  tissue tier (VUILD106MA, TILD113LA) and one is pending (VUILD102MA: its frame is 128 um off and its largest unread region is
  0.593). The nucleus tier is lost at 3, 5, 10 and 25 um on all six, which keep the tissue tier (25 is under 28 um); 8 of 9
  keep it, VUILD102MA stays pending.
- A block of 20 percent of the tissue windows shifted by 100 um (beyond the search range): pending in 45 of 45 trials (largest
  unread region at least 0.159). A 15 um block: the nucleus tier is lost in 43 of 45 trials (two trials, one on TILD080LA and
  one on VUHD090, keep it, because fewer than 10 percent of their report windows lay in the block, which the 0.9 line allows),
  37 keep the tissue tier, which is correct (15 is under 28 um), 6 are pending (5 on VUILD102MA, 1 on TILD049MA).
- Null layers (mirrored, another section's image): pending in 18 of 18; at most 17 windows measured by chance.

Spot and bin layers, simulated (`benchmarks/calibration/keypoints.py`, 100 um pitch, 3.25 mm disc, 20 trials per row, footprint factor 0.35 so a
limit of 35 um): correct frames are measured and keep the tissue tier (covered 0.978 to 0.991, footprint p90 12.7 um); the
footprint p90 of a layer shifted by 30 um is 25 um (inside the limit), by 40 um 28 um, by 55 um 40 um and by 60 um 46 um
(above it), by 150 um 121 um. Since the footprint, the covered share between 0.5 and 0.86 and the outline are cautions and
set no tier, every one of these scenarios (shifts of 30 to 150 um, blocks of 20 percent displaced by 15 or 150 um, a layer
cropped to 80 or 70 percent, covered 0.74 to 0.85) keeps the tissue tier with its cautions. That is a change from the earlier
planted refusals of the simulated route (150 um by the footprint, blocks and crops by covered share 0.86); it is the
consequence of the real-Visium calibration below, which could not separate those checks' good from bad on real sections. The
spot limit that applies to the tier is the tissue limit, 28 um, on the residual of matches the fit did not see; the footprint
caution is reported in `limits_um.footprint_caution`.

Spot layers on real Visium sections (cluster, 23 sections
of six datasets with a hand-made transform, run by `benchmarks/calibration/spot_real.py` on the package's own keypoint route,
21 sections with evidence; calibration sets S-BSST1410 and E-MTAB-11640 (12 sections), reporting sets E-MTAB-11265,
GSE288758, Zenodo-14620362 (9); GSE288607 has no unseen matches and is excluded). Known-good: the hand-made transform
("correct"). Known-bad: the layer's points displaced by 30, 60, 100 and 150 um with the frame kept ("layershift"), the frame
displaced by 30 to 150 um ("shift"), the frame mirrored, a 100 um block of the layer displaced. Each check's value is the
loosest that refuses at least 95 percent of the known-bad on the calibration sets:
- The frame residual of matches the fit did not see (passed share at 28 um) refuses every displaced frame and every mirrored
  frame, on both sets (231 of 231), and refuses none of the 21 placed-right layers: it separates. It verifies the frame
  between the reference and the H&E, not where the layer's own points sit.
- The footprint outline gap, the covered share and the share on tissue do not separate placed-right layers from layers
  whose points were displaced by 60 to 150 um. Footprint over 0.35 pitch flags 17 percent of placed-right layers on the
  calibration sets (33 on the reporting sets) and 17, 33 and 58 percent of the displaced ones at 60, 100 and 150 um; no
  value refuses 95 percent of the displaced layers (the value is 0 um, which refuses 60 percent
  and 17 percent of the placed-right ones). Covered share: the placed-right layers have 0.73 to 0.93 (calibration) and 0.61
  to 0.99 (reporting); the displaced layers 0.75 to 0.85 at the median. Share on tissue: 0 of 21 placed-right layers and 0
  displaced layers fall under 0.8; only the mirrored frames (25 to 33 percent) do.
- Consequence, stated plainly: a displacement of the layer's own points by 60 um (or 100 or 150 um) with a correct
  reference-to-H&E frame is NOT detected by this route and keeps a tier (a tissue tier needs 28 um). A spot layer's tier says
  that the reference image and the H&E agree, with the sections' coordinates carried as given; it does not say the layer's
  points sit where the reference puts them. The three checks are on the record as cautions, with their values.

Not simulated: periodic tissue other than the lattice; centroid noise with heavy
tails. A planted 3 and 5 um displacement of a real frame through LungChat's command was not run, because the command has no
hook to displace a stored frame without a code change in LungChat.

A displacement of the layer frame equal to a multiple of the lattice period of the synthetic test fixtures aliases (the
fixtures are jittered lattices of 13 um pitch, 9 um in the lesion), so the fixtures use 33 um (inside the search) and 97 um
(beyond it); real tissue does not alias.

At 0.5 um per pixel the pipeline gives the same states and offsets as at 0.2 um per pixel (a synthetic section at both, 10 of
10 windows measured, offsets within 0.1 um; two real sections downsampled to 0.5 um with box filtering, JPEG quality 40 and
nearest-neighbour, give the same measured and inconclusive counts as native). No parameter in pixels was found. The pilot's
GSE250346 pyramid on the cluster was not reachable from this machine, so that failure is not explained here.

Neighbour test and the 44 stored LungChat sections (dry run, store untouched; `LungChat/.build-data/scratch_align/after_neighbour_test/COMPARISON.txt`):
over the REPORT windows of 43 measured sections (the Visium section has no measured layer) 374 windows were suspect and 399
inconclusive before the test; 216 suspect and 28 inconclusive windows were resolved (measured at the neighbours' median
offset), 138 suspect and 319 inconclusive stayed unresolved (inconclusive), 72 inconclusive windows had too few neighbours.
Tiers (stored by the earlier measurement, `527a475`, now): stored 21 nucleus, 21 tissue, 2 pending; `527a475` 5 nucleus, 14 tissue,
25 pending; now 17 nucleus, 4 tissue, 23 pending. Against `527a475`: 10 tissue to nucleus, 2 pending to nucleus, 3 pending
to tissue, 3 tissue to pending (VUHD069, VUHD113, VUILD48LA2, all by `covered_share`). All 22 measured sections that are
pending are pending by `covered_share` alone (every one has a tissue-level passed share of at least 0.9; coverage 0.18 to
0.857); the minimum of 0.87 therefore costs 22 of 43 measured sections a tier they would reach at a lower minimum, and it was
set by the planted block, not by these sections. Four of them are within 0.03 of it (THD0011 0.857, TILD175MA 0.857, TILD299MA
0.854, TILD315MA 0.844). What this does not show: that a section with low natural coverage is misaligned; only that a block
of the same size could not be told from it.

Dry run on the 44 stored LungChat sections with the rebuilt detector, the stratified pools and the unread-area rule (store
untouched; `LungChat/.build-data/scratch_align/after_detector_rule/COMPARISON.txt`): stored 21 nucleus-verified, 21
tissue-verified, 2 pending; `527a475` 5, 14, 25; the neighbour-test run 17, 4, 23; now 29, 13, 2. The two pending are the
Visium section (no measured layer) and VUILD102MA (largest unread region 0.657, covered 0.32; its frame was 128 um off).
Against the neighbour-test run: 17 nucleus stay, 4 tissue become nucleus, 8 pending become nucleus, 13 pending become tissue,
none lose a tier. What this does not show: that the sections that now have a tier were aligned better than the stored ones;
29 nucleus-verified sections are more than the stored 21, and the rule (item 3a) lets a section pass whose unread windows are
spread or small. The stored tiers are not replaced.

Dry run again after the window route's choice among candidates became parsimonious (rules a to c, item 3b above; store
untouched; `LungChat/.build-data/scratch_align/after_search_rules/COMPARISON.txt`): 30 nucleus-verified, 12 tissue-verified, 2
pending (the same two). One section changes against the detector-rule run: VUILD105MA2 goes from tissue to nucleus (p90 2.78 um,
covered 0.896); no section loses a tier, and none of the 44 records holds a tier together with a pending code or a "no candidate
reached a tier" sentence. The Visium layer has no image of its own and was written pending with no reason in this run; the
reason is now set at the source (`align._reason`, `tests/test_sentences.py`), after this run.

Placement of the tool on the 75 hand-aligned lung sections, rerun on the cluster with the current source (75 rows of `benchmarks/sets/lung/`, one `tissuetie align` per row with no hint; the hand-made transform is the comparison, not
a ground truth). Of the sections placed within 5 um (p90 distance) of the hand-made transform, how many get a tier (earlier runs:
`30185ac` 66 placed within 5 um and 20 with a tier; `02d4390` 66 and 61). Each row is labelled independent when the frame the
tool started from lies more than 5 um from the hand-made transform: only then is landing within 5 um something the search found. A row whose start is within 5 um of the
hand-made transform is not an independent placement: staying there, or moving a little, says how far the tool moved from the
start and is not an error against the truth.

| Dataset | rows | within 5 um | of those with a tier | independent rows | independent, within 5 um | independent, within 5 um and a tier |
| --- | --- | --- | --- | --- | --- | --- |
| E-MTAB-11265 | 9 | 9 | 9 | 0 | 0 | 0 |
| E-MTAB-11640 | 14 | 14 | 14 | 0 | 0 | 0 |
| GSE250346 | 13 | 10 | 5 | 2 | 2 | 2 |
| GSE288479 | 1 | 0 | 0 | 1 | 0 | 0 |
| GSE288607 | 2 | 2 | 0 | 0 | 0 | 0 |
| GSE288758 | 2 | 2 | 2 | 2 | 2 | 2 |
| GSE297945 | 2 | 0 | 0 | 2 | 0 | 0 |
| GSE315411 | 5 | 5 | 5 | 5 | 5 | 5 |
| S-BSST1410 | 20 | 20 | 20 | 0 | 0 | 0 |
| STHELAR | 2 | 2 | 2 | 2 | 2 | 2 |
| Zenodo-14620362 | 5 | 5 | 5 | 5 | 5 | 5 |
| all | 75 | 69 | 62 | 19 | 16 | 16 |

Not independent: 56 rows, 53 within 5 um, 46 of those with a tier. Independent: 19 rows, 16 within 5 um, all 16 with a tier
(GSE250346 VUILD105MA1 and VUILD48LA1, GSE288758 slides 1 and 2, GSE315411 five, STHELAR two, Zenodo five); the three that are
not within 5 um are GSE288479 SMC19_Visium (4,582 um) and GSE297945 slides 1 and 2 (59.0 and 36.0 um), all pending. 64 of the
75 rows have a tissue-level tier (none nucleus-level), 62 of them within 5 um; the two with a tier that are not within 5 um are
GSE250346 THD0008 (6.8 um) and VUILD102LA (16.5 um). In 13 of the 62 the tool returned the start frame after measuring it
(GSE250346 three, S-BSST1410 eight, E-MTAB-11265 two); the other 49 are placements a proposer found. All 75 rows ran
(exit 0): STHELAR `sdata_lung_s3` is run with `--coordinate-um-per-px 1` (placed at 0.83 um, tissue_verified); without it
the tool refuses by design, the table's unit is not stated and its range does not fit the image in micrometres, which is why
that row was empty in the earlier table. Median p90 distance 0.99 um (median of medians 0.75 um). What this does not show,
plainly:
- For the spot and bin layers (E-MTAB-11265, E-MTAB-11640, GSE288758, GSE315411, S-BSST1410, Zenodo-14620362: 55 of the 62) the
  tier verifies the registration of the reference image to the H&E image, not where the layer's own points sit in that image
  (real-Visium calibration above); a 60 um shift of the points with the frame kept would keep it.
- GSE250346: the start is the dataset's own alignment, the registered H&E image in the Xenium frame with identity in
  micrometres (Xenium Explorer matrix). The hand-made transform is that same frame, so for 11 of the 13 rows (all but
  VUILD105MA1 and VUILD48LA1, which started 5,374 and 3,740 um away from it) p90 from the hand-made transform is how far the tool
  moved from its start and is not an independent placement error. The dataset states about 7 um for this frame (`handmade_stated_um`),
  and the tool's own check of the hand-made frame reads 7.2 um on THD0008, 16.0 on VUILD102LA, 48.0 on VUILD102MA and 18.4 on
  VUILD78LA, against 1.9 and 3.5 on the first two for the tool's placements (VUILD102MA and VUILD78LA stay pending).
- Distance from the hand-made transform (p90, um) on GSE250346, at `30185ac`, `02d4390` and now:
  THD0008 1.98, 6.68, 6.81; VUHD069 1.30, 4.50, 0.75; VUHD095 1.72, 5.20, 1.77; VUILD102LA 6.36, 17.18, 16.53; VUILD102MA 2.17,
  9.72, 7.01; VUILD105MA1 3.58, 3.74, 2.63; VUILD105MA2 2.26, 8.49, 0.55; VUILD48LA1 2.43, 1.66, 0.45; VUILD48LA2 2.69, 0.00,
  0.00; VUILD78LA 0.55, 1.20, 4.30; VUILD78MA 0.87, 0.00, 0.00; VUILD91LA 3.29, 2.17, 0.72; VUILD91MA 0.51, 0.00, 0.00. Four rows
  are still more than 1 um farther from the hand-made transform than at `30185ac`: THD0008 (+4.8), VUILD102LA (+10.2),
  VUILD102MA (+4.8, pending, 0.32 of windows read) and VUILD78LA (+3.7, still within 5 um). The parsimony, decay and error-first
  rules were not tuned to this distance. On these four the tool's own check of the hand-made frame reads worse than its
  placement (above), so the distance is the move away from a start that the tool measures as the worse frame; the comparison
  cannot tell whether the tool or the dataset's frame is closer to the truth, and the expected result (no row more than 1 um
  farther than at `30185ac`) is not met.
- Three sections placed within 5 um lose their tier to the unread area: VUHD069 (largest unread region 0.330), VUILD78LA
  (0.417) and VUILD91LA (0.216); GSE288607 SARH14 and SARH21 (0.24 and 0.20 um from the hand-made transform) are pending because
  the layer has no matches the fit did not see.

Selection cases fixed on this rerun, each with a test that fails against the old rule (`tests/test_alignment_proposers.py`,
`tests/test_alignment_search.py`). In both the better placement was proposed and measured, and was not preferred; no
proposer failed. GSE288758 slide2 (16.0 to 1.89 um from the hand-made transform): features.similarity measured 0.989 um on
matches the fit did not see (covered 0.9415) against the kept placement's 15.18 um (covered 0.9537); the keep rule required
that no share fall at all, so a covered share lower by 0.012 discarded a candidate better by 14 um. The image-keypoint route's rule now allows a
fall of 0.03 (two standard errors) and none in the passed share; the window route allows none. E-MTAB-11640 WSA_LngSP8759312 (18.1 to 1.94 um,
tissue-verified): features.affine measured 0.885 um with covered 0.8564, pending because the earlier minimum was 0.86, and
identity@1 measured 18.8 um with covered 0.8634 and reached the tissue tier; the ranking put the tier first, so the placement
18.8 um off outranked one 0.9 um off. The ranking is now: eligible candidates (passed share at least 0.9, covered at
least 0.5), then the smaller unseen-match p90, then the tier. GSE288607 (7569 and 557 um in `30185ac`) was an unverified
guess replacing a supplied frame; both now keep the supplied frame (0.24 and 0.20 um) and stay pending because there is no
evidence the fit did not see.

Detection-free retest of unread windows (step 2; `benchmarks/calibration/detection_free.py`; evaluated, not adopted). Condition
met: after c was set, placed-right sections still lose a tier to the unread area (above). The retest is the layer's centroid
raster correlated with the haematoxylin optical density of one window (reach 40 um), the peak's sharpness tested against the
sharpness the same statistic has on null layers (95th percentile 4.65, maximum 7.46), accepted only when it agrees with the
median offset of the measured neighbours. On the nine stored sections' base frames, 110 report windows are inconclusive and 39
have no neighbour reference; the retest accepts 1 of them within 2 um (0 with sharpness at least 5) and 5 within 5 um;
among 1,280 inconclusive windows of the planted 100 um blocks it accepts 4 within 2 um (0 at sharpness at least 5) and 26
within 5 um; null layers 0 of 822 within 2 um and 1 within 5 um. It resolves at most one of 110 windows at a tolerance that
does not accept displaced ones, so it is not adopted. It was not run on the GSE250346 0.5 um per pixel pyramids, where the
placed-right sections lose their tier; that remains untested.
