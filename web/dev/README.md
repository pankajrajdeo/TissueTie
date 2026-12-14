# Fixture server for the review app

`server.mjs` implements the routes of `docs/API.md` from static files, so the app in `web/` can be built and
screenshotted without the product backend. **It is a development fixture, not the product backend, and it is never
registered as a command.** It listens on `127.0.0.1` only and serves nothing but `/api`.

```
python3 web/dev/build_fixture.py     # regenerates web/dev/data; needs numpy and pillow, reads nothing else
node web/dev/server.mjs              # port 8787; --port N to change
node web/dev/smoke.mjs [url]         # calls every route; exit code 1 on any failure
```

Node 24, only `node:` built-ins, no npm dependencies. State (saved corrections, decisions, settings, projects made
with `POST /api/projects`) lives in memory and resets when the server restarts. Run the smoke test against a fresh
server to keep the two shipped projects as built: it makes its own project and changes only that one, but it leaves
that project in the list until the next restart.

## Projects

| Project id | Name | Folder (fake) | Pairs |
| --- | --- | --- | --- |
| `listed-practice` | Listed results | `/home/demo/projects/listed-practice` | 12 listings |
| `synthetic-practice` | Synthetic practice | `/home/demo/projects/synthetic-practice` | 6 synthetic |

`POST /api/projects/open` accepts only those folders (and folders of projects made during the run).
`POST /api/projects` answers at once with the new project and a six-second `align_new` job; when the job is done the
project holds the six synthetic pairs, under the name and folder that were sent.

## The measurement the fixture follows

Each synthetic pair is measured in 200 um windows against its planted truth: a window is `measured`, `inconclusive`
(a deterministic share of windows, plus a planted block for `synthetic-xenium-proposed`) or `not_measurable` (too few
points). The tier follows the covered share, the passed share and the largest connected unread group, as in
`docs/MEASUREMENT.md`, a measurement that earns no tier is pending, and a pending record carries a `reason` written the way the backend writes it.
`synthetic-xenium-proposed` is pending and `proposed_unverified`; `synthetic-visium-caution` keeps its tier and is in
`needs_review` because of a caution. These two reuse the points and images of `synthetic-xenium-cells` and
`synthetic-visium-ok`.

## What is listed and what is synthetic

Nothing in the fixture is a picture or a measurement of a real slide. `build_fixture.py` generates every file in `data/` from fixed seeds.

**Listed (12 pairs):** `listed-01` to `listed-12`, generated records of a section's result: layer, tier, error, method, status and
reasons, with made-up subject names (`synthetic-1` to `synthetic-4`) and groups (`listed-set-A`, `listed-set-B`). Six of them carry a
generated tissue picture (a seeded pink texture with purple nucleus dots, re-encoded as JPEG, longest side 1400 px, thumbnail
320 px) and the note "A generated tissue picture stands in for the section; it is not an image of any real slide." The tiles route
serves the whole file for `z=0, x=0, y=0` (one level, `tile_size` = the long side). Listed pairs have no molecular points:
`points.count` is 0, `correctable` is false, the points route answers `n = 0`, preview and save answer `refused`. Their tier is
derived from the listed error with the limits in force.

**Synthetic (4 pairs):** `synthetic-visium-ok`, `synthetic-visium-shifted`, `synthetic-xenium-cells`,
`synthetic-xenium-flipped`, group and subject `synthetic`. Each has a generated tissue picture (2048 x 1536 px at 2 um/px,
a seeded pink texture with purple nucleus dots, an irregular mask with holes, white background), a JPEG pyramid of
4 levels with 256 px tiles, and points with a known true placement. The Visium pairs have a hexagonal lattice (100 um
pitch, 55 um spots, in-tissue only), a "Space Ranger image" reference (the same scene, desaturated, blue-tinted, blurred,
resampled into the tissue frame under the stored transform) and an automatic-step picture (PNG). The Xenium pairs have
about 4,300 to 4,700 cells placed at the nuclei drawn in the picture and no reference.

| Pair | Planted error in the stored transform | Result at start |
| --- | --- | --- |
| `synthetic-visium-ok` | about 1.5 um offset | `tissue_verified`, `verified` |
| `synthetic-visium-shifted` | 14 um offset and 0.6 degree rotation | `tissue_verified`, `needs_review` (`marginal`) |
| `synthetic-xenium-cells` | 5 um offset | `tissue_verified`, `verified`; a nudge of (-3, -4) reaches `nucleus_verified` |
| `synthetic-xenium-flipped` | mirrored left to right about the centre of the points | `pending`, `needs_review`; a flip `x` fixes it |

**The fixture measures against a planted ground truth, which a real backend cannot do, and it does not look at pixels.**
`residual_um` is the 90th percentile of the distance between a candidate-transformed point and its true tissue position,
over the "unseen" half of the points (checkerboard windows of 400 um in the true tissue frame), plus a small seeded noise
floor (0.4 um for cells, 1.2 um for spots, scaled by 0.85 to 1.15 from a hash of the section name, so repeated
measurements are identical). `fitted_um` is 0.9 times the same statistic on the other half, plus 0.8 times the noise floor.
`null_um` is the unseen statistic with the points displaced by one pitch (100 um for spots, 40 um for cells). Tiers come
from the live limits in the settings in effect; `nucleus_verified` is possible only for cell units. A preview with an
identity correction therefore reproduces the stored tier exactly (the smoke test checks this for all four pairs).

Corrections follow the contract: nudge, flip and rotate are about `centre_um` (the centroid of the points under the stored
transform) and are applied after the stored transform, in the order flip, rotate, nudge; flip `x` mirrors left to right,
flip `y` top to bottom, rotation is clockwise on screen; `landmarks` fit a least-squares affine (at least 3 rows, else
`invalid`); `matrix` is a replacement. `save` stores the new matrix as `manual` with `saved {by: "fixture user", at}`,
recomputes tier, status and reasons, and clears any decision.

## Other routes

- `GET /api/files` serves the hand-written tree in `data/files.json` (home `/home/demo`; no private paths; file sizes are made up).
- `POST /api/projects/inspect` classifies by file name and extension only; a path with the segment `missing` answers a `Detection` with
  `ready: false`, that file `ok: false` and a problem sentence.
- Settings: all keys of the configuration table plus the 15 shortcut actions, per scope (user, and one per project) in memory;
  `PUT` validates type, `min`, `max`, `choices`, list members, key clashes and the order of the limits and answers `invalid` with `fields`.
  `methods.components` offers `elastix` (installed) and `learned_matcher` (not installed, a fixture-only example).
- `propose` takes 5 seconds, with progress per item. For synthetic pairs one extra deterministic candidate (`nucleus_density`) is added;
  on `synthetic-visium-shifted` it is kept and the stored transform improves to about 2.5 um (and the reference tiles switch to the improved cut);
  on `synthetic-xenium-flipped` three failing candidates are added and the section stays pending, with the note
  "Tried 4 ways of aligning; none passed the limits." Listed pairs finish with only a note. Cancel works.
- Export: `transforms` (a zip when more than one), `explorer_csv` (cell pairs only: the 3 x 3 matrix mapping tissue-image pixels to Xenium pixels is
  derived from the inverse of the stored layer -> tissue matrix, the image um per pixel and a fixture Xenium pixel size of 0.2125 um, so the matrix
  is illustrative of the format), `summary` (`tsv` default, `csv`, `json`, with the contract's columns).
- A saved correction does not re-cut the reference tiles: they are static files, cut for the starting and the improved placement only.

## Quality, residual map, import and export gates

- Listed sections have no points, so they have no error statistics and no residual map, and no orientation record.
- Synthetic pairs: the orientation is read from the stored transform (no ratio), `error_stats` are computed on the held-out 400 um blocks, and
  `residual_map` is the median per-point distance in 200 um windows, with `min_points` 6 for cells and 3 for spots; a window below that has a null.
- `POST .../import` accepts `explorer_csv` (the inverse of the fixture's export) and `tissuetie_record`; it measures and stores nothing. Space Ranger
  and Loupe JSON is not implemented: its layout is the server's to define, so `capabilities.import_formats` does not list it and the app hides it.
- Export refuses a `pending` pair with `conflict` and one sentence when `items` names it; a batch leaves such pairs out and lists them in
  `NOT_EXPORTED.txt`. A `region_level` pair gets `__region_only` in its file name and `tier` inside the record; the fixture holds no such pair, because a measurement never awards that tier, and it refuses an export of a pending pair as the backend does.
- A `propose` job on sections that are all listed fails with one sentence (section, step, number, limit, next action); the fixture cannot re-measure them.
- `methods.allow_warp` is stored but has no effect: the fixture has no warp proposer.

## Files

`server.mjs` (routes), `lib/` (`store.mjs` projects, sections, corrections and jobs; `measure.mjs`; `geometry.mjs`; `settings.mjs`; `detect.mjs`;
`exports.mjs`; `importer.mjs`; `quality.mjs`; `jobs.mjs`; `http.mjs`), `build_fixture.py`, `smoke.mjs`, `fixture_checks.mjs`, `data/` (generated, committed: `listed_sections.json`, `images/`, `thumbs/`,
`synthetic/`, `tiles/`, and the hand-written `files.json`).
