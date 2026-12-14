# HTTP contract between the review app and `tissuetie serve`

The review app in `web/` talks to a local backend only through the routes below. Anything not listed here is not part of
the contract and the app does not use it. `web/dev/` holds a fixture server that implements exactly this document from
static files; it is for developing and screenshotting the app and is not the product backend.

Generalised on 10 December 2026 from the alignment routes of the LungChat onboarding console (LungChat commit
`fa78729d`, working tree of that day): the section table, the section view, preview, save, review decision, the
re-propose job, the slide tiles, the cell buffer and the registered reference view. LungChat names are gone: a
LungChat "dataset" is a **project** here and a LungChat "review" is a **decision**.

## Conventions

- Base path `/api`. JSON in and out (UTF-8), except tiles, thumbnails, the point buffer and exports. The server listens
  on `127.0.0.1` only; there is no login. Paths in requests are paths on the machine that runs the server.
- Lengths are micrometres (`um`). **Tissue frame**: the tissue image's level 0, origin top-left, x right, y down, in
  micrometres. A **matrix** is `[[a, b, tx], [c, d, ty]]` and maps a point `(x, y)` to `(a x + b y + tx, c x + d y + ty)`.
- Ids (`project`, `section`, `layer`) are opaque strings, URL-encoded in paths. A **pair** is one section and one layer;
  every queue row, measurement and decision belongs to a pair. Most projects have one layer, and the app shows the
  layer name only when a project has more than one.
- Times are ISO 8601 in UTC. Errors are HTTP 4xx or 5xx with
  `{"error": {"code": string, "message": string, "fields"?: {key: message}}}` where `message` is one plain sentence a
  biologist can read. Codes: `not_found`, `invalid`, `refused` (alignment not allowed, for example a held-out subject),
  `not_displayable` (the data-use terms forbid showing images; tile routes answer 403), `busy`, `conflict`, `failed`.
- A number the backend could not measure is `null`, never `0`. A tier is never sent without the residual that earned it,
  except `pending` with `residual_um: null`.

## Vocabulary

```
Tier         "nucleus_verified" | "tissue_verified" | "region_level" | "pending"
Unit         "spot" | "bin" | "cell"
Platform     "visium" | "visium_hd" | "xenium" | "cell_table" | "unknown"
Status       "verified"        measured above the bars with no flag; no person is needed
             "needs_review"    a person has to look (reasons say why)
             "accepted"        a person looked and kept it
             "flagged"         a person asked for a re-check
Reason       {"code": "pending" | "proposed_unverified" | "caution" | "region_level" | "marginal" | "large_warp" |
                      "checks_disagree" | "not_measured" | "footprint_conflict" | "scale_conflict",
              "text": string}
```

Tiers come only from a measured residual. `residual_um` everywhere is the 90th percentile of the distance, in
micrometres, measured on tissue the fit did not see ("unseen"). `fitted_um` is the same statistic on the half the fit
used. Limits (`limits`) are in settings; a tier is earned when `residual_um <= limit` and the check had enough matches.

| Tier | Earned when | Plain meaning |
| --- | --- | --- |
| `nucleus_verified` | nucleus residual <= `limits.nucleus_um` | each cell sits on its own nucleus |
| `tissue_verified` | residual <= `limits.tissue_um` | spots or bins sit on the right tissue structures, within the limit |
| `region_level` | a stored tier: given only to a layer whose unit is `regions`; a measured residual above the tissue limit is `pending` | the right piece of tissue, not the right spot |
| `pending` | anything else, or not measured | not usable: do not join this section's molecules to its image |

## Row and detail shapes

```
SectionRow = {
  "section": string, "layer": string, "subject": string | null, "group": string | null,
  "unit": Unit, "platform": Platform, "n_points": integer,
  "tier": Tier, "residual_um": number | null, "fitted_um": number | null,
  "proposer": string | null,          // id from the proposer list, e.g. "image_features"; null when nothing was proposed
  "proposer_label": string | null,    // plain words, e.g. "Matched image features"
  "source": "proposed" | "supplied" | "manual",
  "kind": "affine" | "warp",
  "status": Status, "reasons": [Reason],
  "reason": string | null,            // the sentence that says why the section is pending, shown as it is; null when the tier holds
  "next_steps": [string],             // plain sentences saying what to do next; empty when nothing is left to do (the app does not show them yet)
  "proposed_unverified": boolean,     // true when a placement is proposed for review and no candidate reached a tier; the tier is then "pending"
  "thumbnail": string | null,         // URL of the thumbnail route, null when no image may be shown
  "changed_at": string | null,
  "has_residual_map": boolean         // proposed: true when GET .../residual_map answers; the app shows no map control otherwise
}

SectionDetail = {
  ...SectionRow,
  "project": string,
  "matrix": [[number]] | null,        // layer micrometres -> tissue micrometres, as stored; null when there is no transform
  "centre_um": [number, number],      // centre of the points under the stored transform; the pivot of flips and quarter turns
  "residual": { "unseen_um": number | null, "fitted_um": number | null,
                "n_unseen": integer, "n_fitted": integer, "windows_unseen": integer,
                "null_um": number | null,                  // same statistic for a displaced copy; the fit must beat it
                "basis": string },                         // what was matched, e.g. "image keypoints", "nuclei", "tissue outline"
  "start": { "matrix": [[number]] | null, "tier": Tier, "residual_um": number | null, "source": string } | null,
  "candidates": [Candidate],          // everything the automatic step tried, best first
  "cross_checks": [CrossCheck],
  "decision": { "by": string | null, "at": string | null, "note": string | null } | null,
  "saved": { "by": string, "at": string } | null,   // a correction a person saved
  "image": { "width": integer, "height": integer, "um_per_px": number, "tile_size": integer, "levels": integer,
             "tiles": string, "displayable": boolean } | null,
  "reference": { "label": string, "tiles": string } | null,   // null when reference tiles cannot be served under the stored transform
  "points": { "url": string, "count": integer, "diameter_um": number, "unit": Unit, "legend": [{"code": integer, "label": string}] },
  "picture": string | null,           // URL of the automatic step's own picture (PNG), when it made one
  "correctable": boolean, "why_not": string | null,
  "notes": [string], "limits": Limits,
  "quality": Quality | null,          // proposed, see "Proposed additions"
  "residual_map": string | null       // proposed: URL of the residual map route, null when there is none
}

Candidate = { "id": string, "proposer": string, "label": string, "tier": Tier,
              "fitted_um": number | null, "unseen_um": number | null, "n_unseen": integer,
              "chosen": boolean, "beat_start": boolean | null,
              "note": string | null }                      // plain words: why it was kept or dropped
CrossCheck = { "id": string, "label": string, "value_um": number | null, "limit_um": number | null,
               "flag": boolean, "note": string | null }    // "Loupe alignment file agrees within 2.1 um"
Limits = { "nucleus_um": number, "tissue_um": number, "region_um": number }
Measurement = {
  "measured": boolean, "reason": string | null,            // reason when not measured
  "tier": Tier, "residual_um": number | null, "fitted_um": number | null,
  "n_unseen": integer, "n_pairs": integer | null,          // pairs = landmark pairs in the request
  "landmark_fit_um": number | null,                        // how well the person's pairs fit each other
  "matrix": [[number]] | null,                             // the transform this correction would store
  "current": { "tier": Tier, "residual_um": number | null }  // what is stored now
}
```

`tiles` is a URL template with `{z}`, `{x}`, `{y}`. Level `levels - 1` is full resolution; level `z` is scaled by
`1 / 2^(levels - 1 - z)`; tiles are `tile_size` pixels, JPEG, served from the tissue image's pixel grid.

## Routes

### Server and projects

| Route | Request | Response |
| --- | --- | --- |
| `GET /api/server` | | `{"name": "tissuetie", "version": string, "config_file": string, "user_config_file": string, "capabilities"?: Capabilities, "development"?: {"title": string, "notes": [string]} \| null}` `development` is present only on a development fixture; the app then shows one separate banner with the notes. A real server omits it or sends null |
| `GET /api/projects` | | `{"projects": [Project]}` recent and open projects |
| `GET /api/projects/{p}` | | `Project` |
| `POST /api/projects/open` | `{"path": string}` a project folder | `Project`; `invalid` when the folder holds no project |
| `POST /api/projects/inspect` | `{"tissue_image": string \| null, "molecular": [string], "reference_image"?: string, "alignment_file"?: string}` | `Detection` (reads file headers only; changes nothing) |
| `POST /api/projects` | `NewProject` | `{"project": Project, "job": Job}` writes the project folder and starts the first alignment |
| `GET /api/files?path=` | path of a folder (empty: the user's home) | `{"path": string, "parent": string \| null, "entries": [{"name": string, "kind": "dir" \| "file", "size": integer \| null, "role": string \| null}]}` `role` is the detected kind of file, for example `"tissue_image"` |

```
Project = { "id": string, "name": string, "path": string, "platform": Platform, "layers": [{"id": string, "unit": Unit, "platform": Platform, "label": string}],
            "n_sections": integer, "counts": {"nucleus_verified": integer, "tissue_verified": integer, "region_level": integer, "pending": integer,
                                              "needs_review": integer}, "display_images": boolean,
            "limits": Limits, "updated_at": string }
Detection = { "platform": Platform, "unit": Unit | null, "ready": boolean,
              "files": [{"path": string, "role": "tissue_image" | "positions" | "counts" | "cells" | "scale_factors" | "reference_image" | "alignment_file" | "other",
                         "label": string, "ok": boolean, "note": string | null}],
              "tissue_um_per_px": {"value": number, "source": string} | null,
              "problems": [string] }                           // each a plain sentence; empty when ready
NewProject = { "name": string, "folder": string, "sections": [{"name": string | null, "tissue_image": string, "molecular": [string],
               "reference_image"?: string, "alignment_file"?: string}] }
```

`counts.needs_review` counts the rows that need a person: a row a person flagged, and a row whose status is `needs_review` when
its tier is `pending` or `region_level` or when it carries a reason code other than `pending` and `region_level` (for example
`caution`, `marginal`, `large_warp`, `checks_disagree`, `proposed_unverified`, `not_measured`, `footprint_conflict`,
`scale_conflict`). `region_level` is a tier a record stores; a pending record's residual never makes it one. A tiered row with no such code
is `verified` and is not counted. The four tier counts add up to `n_sections` (pairs).

Reason codes: `pending` (no tier; `reason` says which conditions failed, each with its value and need), `proposed_unverified`
(no candidate reached a tier and the best-ranked placement is offered for review, never as verified), `caution` (a footprint,
coverage or on-tissue check of the image-keypoint route fired; the text is the caution with its values and the tier stays),
`region_level`, `marginal` (the residual interval reaches past the nucleus limit), `large_warp`, `checks_disagree`,
`not_measured`, `footprint_conflict` and `scale_conflict` (the layer's footprint, or the scale its placement implies, conflicts with
the image: the tier is `pending` however small the measured error, and the section is never exported as region level). A row holds a
tier or a pending `reason`, never both: a tier means no `pending` or `proposed_unverified` code
and `reason` null; `pending` means a `reason`.

### The queue and one section

| Route | Request | Response |
| --- | --- | --- |
| `GET /api/projects/{p}/sections` | | `{"project": string, "rows": [SectionRow], "limits": Limits}` project order; the app sorts |
| `GET /api/projects/{p}/sections/{s}/{l}` | | `SectionDetail` |
| `POST .../{s}/{l}/preview` | `{"correction": Correction}` | `Measurement`; **measures, writes nothing** |
| `POST .../{s}/{l}/save` | `{"correction": Correction, "replace_warp"?: boolean}` | `{"row": SectionRow, "measurement": Measurement}` measures, stores the transform as `source: "manual"` with the user name and time, and records the new tier |
| `POST .../{s}/{l}/decision` | `{"decision": "accepted" \| "flagged", "note"?: string}` | `{"row": SectionRow}` changes status only, never the tier |
| `POST /api/projects/{p}/propose` | `{"items": [{"section": string, "layer": string}]}` | `Job` proposes again and re-measures, without re-reading the molecular files more than needed; a `proposers` field is refused with `invalid` |

```
Correction =
    { "nudge_um"?: [number, number], "flip"?: "x" | "y", "rotate_deg"?: 90 | 180 | 270 }   // about centre_um, applied after the stored transform and after any warp; the nudge is in the tissue frame
  | { "landmarks": [[number, number, number, number]] }   // rows: layer x, layer y, tissue x, tissue y, in micrometres; at least 3; the server fits an affine
  | { "matrix": [[number]] }                              // a full replacement, layer micrometres -> tissue micrometres
```

`save` on a section whose stored transform is a `warp` refuses a `matrix` or `landmarks` correction (it would replace
the warp with a rigid one) with `conflict` unless `replace_warp` is true. A `nudge`, `flip` or `rotate` is applied
after the warp and keeps it. `correctable: false` means preview and save answer `refused`; `why_not` says why.

A stored transform is a `matrix` (two rows; the base matrix of a warped transform), a `warp` when it has one, and a
`post` matrix (two rows) when a nudge, flip or rotation was applied after a warp. Points go through the base matrix,
the warp and the post matrix in that order, in `preview`, `save`, `points`, `apply` and every export. Older records
with only a matrix, or a matrix and a warp, read as before.

`preview` and `save` measure with the call `tissuetie check` makes: the section's stored nucleus positions and the
reader options it was aligned with (`--table`, `--scalefactors`, `--coordinate-um-per-px`, `--bin-size`). `save` writes
the new transform and its measurement map as one revision (a folder under `revisions/` in the section's folder) and
then switches the section's `revision.json` to it; the section's `transform.json` and `measurement.json` are replaced
by copies afterwards. A save that stops before the switch leaves the previous revision the one that is read.

### Images and points

| Route | Response |
| --- | --- |
| `GET /api/projects/{p}/sections/{s}/{l}/tiles/tissue/{z}/{x}/{y}.jpg` | tissue image tile; `403 not_displayable` when the project's data-use terms forbid showing images |
| `GET .../tiles/reference/{z}/{x}/{y}.jpg` | the layer's own picture (for example the Space Ranger image) resampled into the tissue frame under the **stored** transform, same pixel grid and levels as the tissue image; white where it has no data. The app draws it under a live correction by applying the same correction matrix, so it moves with the points |
| `GET .../thumbnail.jpg` | the tissue image, long side at most 320 px |
| `GET .../picture.png` | the automatic step's own picture of the alignment, when `picture` is not null |
| `GET .../points?frame=stored\|start&m=a,b,tx,c,d,ty` | the molecular points as one binary buffer |

Point buffer: `application/octet-stream`, little endian, for `n` points: `n` float32 x, then `n` float32 y (tissue
frame micrometres, after the stored transform, or the start transform with `frame=start`, and after `m`), then `n`
uint16 `code`. `m` is optional: a correction matrix in the same form as `Correction.matrix` but applied **after** the
stored transform (its default is the identity). The app applies corrections itself, locally, with the same arithmetic,
and uses `m` only to check agreement and for exports. Headers: `X-Point-Count` (n), `X-Point-Total` (how many the
section has; the server may thin a very large cell table uniformly and then `X-Point-Count < X-Point-Total`),
`X-Point-Diameter-Um` (the physical diameter: 55 for a Visium spot, the bin size for a bin, 0 for a cell, which the app draws at a nominal size),
`X-Legend` (JSON `[{"code": integer, "label": string}]`). A section with no molecular points to show answers `n = 0`.

### Jobs

| Route | Request | Response |
| --- | --- | --- |
| `GET /api/jobs/{id}` | | `Job` |
| `GET /api/projects/{p}/jobs` | | `{"jobs": [Job]}` the project's recent jobs, newest first |
| `POST /api/jobs/{id}/cancel` | | `Job` |

```
Job = { "id": string, "kind": "propose" | "align_new", "project": string | null,
        "state": "queued" | "running" | "done" | "failed" | "cancelled",
        "progress": { "done": integer, "total": integer, "step": string | null, "message": string | null },
        "started_at": string | null, "finished_at": string | null,
        "items": [{"section": string, "layer": string}],
        "error": string | null }
```

The app polls `GET /api/jobs/{id}` once a second while `state` is `queued` or `running`, and re-reads the queue when it
becomes `done`. `message` is a plain sentence ("Matching image features on section 3 of 20").

### Settings

`Settings` is a flat object keyed by the dotted keys of the configuration-file table below (`"limits.tissue_um": 28`).

`GET /api/settings` returns `{"scope": "project" | "user", "file": string, "values": Settings, "defaults": Settings,
"fields": [Field], "available": {"components": [Choice]}}`. With a project open (query
`?project={p}`) the file is that project's `tissuetie.toml`; without one it is the user file. `PUT /api/settings`
takes `{"project"?: string, "values": {key: value}}` (dotted keys, only the keys that change) and returns the same
object; invalid keys answer `invalid` with `fields`. `POST /api/settings/reset` takes `{"project"?: string, "keys"?: [string]}`
(no `keys`: everything) and returns the same object. The command line reads the same file, so a setting means the same
in both.

```
Field = { "key": string, "group": "limits" | "methods" | "overlay" | "display" | "export" | "review" | "shortcuts",
          "label": string, "description": string,           // one plain sentence saying what it changes
          "type": "number" | "integer" | "boolean" | "choice" | "list" | "key",
          "unit": string | null, "min"?: number, "max"?: number, "choices"?: [string], "default": any }
Choice = { "id": string, "label": string, "installed": boolean, "note": string | null }
```

### Export

`POST /api/projects/{p}/export` takes `{"kind": "transforms" | "explorer_csv" | "summary", "format"?: "json" | "csv" | "tsv",
"items"?: [{"section": string, "layer": string}]}` (no `items`: every pair) and answers a file with `Content-Type`
and `Content-Disposition: attachment; filename="..."`. More than one file is a zip.

- `transforms`: one JSON per pair, `{"section", "layer", "unit", "tier", "residual_um", "fitted_um", "matrix",
  "warp"?, "proposer", "source", "status", "limits", "measurement_kind", "measured_at", "tissuetie_version"}`;
  `matrix` maps layer micrometres to tissue-image micrometres; `limits` are the limits the pair was measured against,
  `measurement_kind` is how the error was measured (the `basis` of `residual`), `tissuetie_version` is the package version.
- `explorer_csv`: the Xenium Explorer image-alignment CSV, three rows of three comma-separated numbers mapping tissue-image
  pixels to Xenium pixels. Only `unit: "cell"` pairs have one; a request that holds none answers `invalid`.
- `summary`: one row per pair, columns `project, section, layer, subject, group, unit, platform, n_points, tier,
  residual_um, fitted_um, proposer, source, kind, status, reasons`, tab separated for `format: "tsv"` (the default),
  comma separated for `csv`, an array of objects for `json`. `reasons` joins the reason codes with `;`.
- The **figure** is not a route. The Report screen draws it from the queue rows (`GET .../sections`), as SVG or PDF with
  real text. The command line writes the summary table; the figure stays in the app for now.

## Proposed additions

These are what the review app reads beyond the routes above. Each is optional for the server: when a field or route is
missing the app hides the control that needs it and never fills in a number of its own. The fixture implements all of
them except the two vendor formats named under Import and export.

### Capabilities

`GET /api/server` may carry `"capabilities": {"residual_map": boolean, "import_formats": [string], "export_kinds": [string]}`.
The app shows the residual map only when `residual_map` is true, offers only the import formats listed, and offers only
the export kinds listed. A server that sends no `capabilities` gets none of these controls.

### Quality of the placement

```
Quality = {
  "orientation": {
    "rotation_deg": 0 | 90 | 180 | 270,       // the orientation chosen: layer mirrored left to right first when "mirrored", then turned clockwise (y down)
    "mirrored": boolean,
    "basis": string,                          // what chose it, e.g. "inliers of the independent registration of nuclei to haematoxylin"
    "best": number | null, "second_best": number | null,   // the score of the chosen and of the next-best orientation
    "second_best_orientation": {"rotation_deg": integer, "mirrored": boolean} | null,
    "ratio": number | null,                   // best / second_best; null when only the chosen one was scored
    "ambiguous": boolean | null               // the server's own rule for "too close to trust"; the app never applies a threshold of its own
  },
  "pixel_size": {
    "declared_um_per_px": number | null, "implied_um_per_px": number | null,
    "implied_by": string                      // how the implied number was found, e.g. "the scale of the registration"
  } | null,
  "error_stats": {
    "per_point": {"noun": "spot" | "nucleus" | "cell" | "bin", "median_um": number, "p90_um": number, "n": integer},
    "systematic_offset": {"median_um": number, "window_um": number, "n_windows": integer} | null
  } | null,
  "route": string | null,                     // what was read, e.g. "nucleus density" or "image keypoints"
  "covered_share": number | null,             // share of the layer's windows (or points) the measurement could read
  "passed_share": {"nucleus_level": number | null, "tissue_level": number | null} | null,
  "inconclusive_share": number | null,
  "largest_unread_share": number | null,      // the largest connected group of unread windows, as a share of the section
  "n_windows": integer | null, "n_measurable": integer | null, "n_measured": integer | null, "n_inconclusive": integer | null,
  "needs": {"covered_share": number, "passed_share": number, "largest_unread_share_max": number | null} | null,   // what the tier needs
  "cautions": [string],                       // each a sentence with its value; any one that fires puts the section in needs_review
  "registration_error": {"median_um": number | null, "p90_um": number | null, "p90_interval_um": [number, number] | null,
                         "median_interval_um": [number, number] | null},
  "cross_check": object | null,
  "reason": string | null,                    // why the section is pending
  "verified": string | null,                  // one sentence: what was checked and the number
  "not_verified": string | null               // one sentence: what the number does not show
}
```

For the image-keypoint route (spots, bins and serial sections read against the layer's own image) `not_verified` says that the
tier verifies the registration of the H&E image to the layer's own image, not where the layer's points sit in that image.

`per_point.p90_um` is the number the tier comes from (it equals `residual.unseen_um`); `median_um` is the median of the
same per-point distances on unseen tissue. `systematic_offset` is the median, over square windows of `window_um`
(200) that hold unseen tissue and enough points, of the length of the window's median displacement vector; it is a
different number from the first and can be small while the 90th percentile is large. `error_stats` is null when the points
are not loaded, and a null is shown as "not measured", never as zero.

### `GET /api/projects/{p}/sections/{s}/{l}/residual_map`

```
ResidualMap = {
  "window_um": number,                         // side of one square window, in tissue micrometres, from the tissue origin
  "min_points": integer,                       // a window with fewer points than this carries no number
  "extent_um": [number, number],               // width and height of the tissue image in micrometres
  "windows": [{"x": integer, "y": integer,     // window index: x * window_um is the left edge, y * window_um the top
               "n": integer,                   // points of the layer in the window
               "state": "measured" | "inconclusive" | "not_measurable",
               "offset_um": [number, number] | null,   // the window's systematic offset vector, null unless measured
               "length_um": number | null,     // the length of that vector, null unless measured
               "report": boolean,              // a window the published number comes from
               "pool": integer | null,
               "resolved_by_neighbours": boolean,
               "reason": string | null,        // a sentence: why a window that is not measured is not
               "passed_nucleus_level": boolean, "passed_tissue_level": boolean, "size_um": number}]
}
```

Only windows of the stored window map are listed. `not_found` when the section has no window map.

### Import and export

`POST .../{s}/{l}/import` takes `{"format": string, "text": string}`: the text of a file the person chose in the app.
It answers `{"format": string, "matrix": [[number]], "measurement": Measurement}`. It parses, measures like `preview`, and
**stores nothing**: an imported transform is a starting point that is measured and never trusted. The person then saves it
as a `matrix` correction. A section that is not `correctable` answers `refused`; text that is not that format answers
`invalid` with a sentence that says what is wrong with the file.

| `format` | Input | Status |
| --- | --- | --- |
| `explorer_csv` | the Xenium Explorer image-alignment CSV, the inverse of the export below | in the fixture |
| `tissuetie_record` | a `transforms` JSON this tool wrote; only `matrix` is read | in the fixture |
| `space_ranger_json` | a Space Ranger or Loupe Browser manual alignment JSON | **not in the fixture**: its layout is the server's to define, so the app hides it until `import_formats` lists it |

`export` gains `space_ranger_json` in the same way (the same file written back), listed in `capabilities.export_kinds`
only when the server writes it; the fixture does not.

Export for pairing is refused for a pair whose tier is `pending` ("Not usable yet"). With `items` naming such a pair the
answer is `conflict` with one sentence that names the section, the tier and the reason. Without `items`, such pairs are left
out and a `NOT_EXPORTED.txt` in the zip lists them; when every pair is left out the answer is `conflict`. A `region_level`
pair is exported, but `__region_only` is added to its file name before the extension, and the `transforms` record carries
`tier` and `tier_label` inside. The Explorer CSV has no room for text, so it carries the tier in the name only.

### Failures are sentences

Every `error.message`, every `Job.error`, every `Job.progress.message` of a failed job and every `Reason.text` is one or two
whole sentences that start with a capital and end with a full stop, and that give the number that failed, the limit it failed
and what to do next. A reason never starts with the section's name: the app shows the section beside it. The app shows the
message as it is. It never shows "Failed" alone and never a stack trace; a message
that looks like a stack trace is replaced by "Something went wrong on the server; see its log."

### Settings

`methods.allow_warp` (boolean, default true): whether a run may propose a non-rigid warp. It is read from the project's `tissuetie.toml` before the search starts (`tissuetie align`, `align_section`, and the runs the app starts), so with it off no warp candidate is built and every proposed frame is affine. The server also drops a warp that a run's stored record holds while the setting is off, stores the affine base as a new revision and measures it again, so the tier is the affine record's own; with the search gated, a run's own result does not reach that step.

## The configuration file

One plain TOML file, `tissuetie.toml`, in the project folder; settings without a project open use
`~/.config/tissuetie/tissuetie.toml`. A key missing from the project file falls back to the user file, then to the
default. The app writes only the keys a person changed. The command line reads the same keys, and the app and the
command line therefore agree.

| Key | Type | Default | What it changes |
| --- | --- | --- | --- |
| `limits.nucleus_um` | number, um | 3 | The largest error on unseen tissue for a section to count as cell-accurate |
| `limits.tissue_um` | number, um | 28 | The largest error for a section to count as tissue-accurate |
| `limits.region_um` | number, um | 100 | The largest error for a section to count as region-level |
| `methods.allow_warp` | boolean | `true` | Whether a run may propose a non-rigid warp; read before the search, off keeps every proposed frame affine |
| `methods.components` | list of ids | `["elastix"]` | Which optional components may be used, such as the non-rigid refinement |
| `overlay.point_scale` | number | 1 | How large points are drawn, as a multiple of their true size |
| `overlay.opacity` | number 0.1 to 1 | 0.8 | How solid the points look over the tissue |
| `overlay.colour` | choice | `"yellow"` | The colour of the points: `magenta`, `green`, `cyan`, `yellow`, `white`, `black` |
| `overlay.outline` | boolean | true | Whether each point gets a thin light outline so it stays visible on dark tissue |
| `overlay.compare` | choice | `"overlay"` | How the review screen opens: `overlay`, `checkerboard` or `swipe` |
| `overlay.checker_um` | number, um | 160 | The size of one square of the checkerboard |
| `review.nudge_step_um` | choice | 5 | How far one arrow press moves the points: 1, 5, 20 or 50 |
| `display.length_unit` | choice | `"um"` | Whether lengths are shown in micrometres or millimetres |
| `display.number_format` | choice | `"locale"` | Whether numbers follow the browser's language (`locale`) or use a plain point and no grouping (`plain`) |
| `display.theme` | choice | `"system"` | `system`, `light` or `dark` |
| `display.density` | choice | `"comfortable"` | `comfortable` or `compact` spacing |
| `export.kinds` | list | `["transforms", "summary"]` | What a batch export writes: `transforms`, `explorer_csv`, `summary` |
| `export.table_format` | choice | `"tsv"` | `tsv` or `csv` for the summary table |
| `export.figure_format` | choice | `"svg"` | `svg` or `pdf` for the report figure |
| `shortcuts.<action>` | key | below | The key bound to an action |

Shortcut actions and defaults: `next` `j`, `previous` `k`, `accept` `a`, `flag` `f`, `save` `s`, `reset` `r`,
`propose` `p`, `flip_x` `x`, `flip_y` `y`, `rotate_cw` `e`, `rotate_ccw` `q`, `compare` `c`, `points` `v`,
`landmarks` `l`, `help` `?`. The arrow keys nudge and are not rebindable; Shift makes a nudge five times larger.

## What the app never assumes

It never reads a tier from anything but `tier`; it never computes a tier itself, except to say what tier a
`Measurement` would earn, which it reads from `Measurement.tier`. It sorts the queue itself (needs review first, then
lowest tier, then largest error). It never writes a file on the server except through the routes above.

## Decisions on the open questions

These were open when the app was built against the fixture and are settled; the server is built to them.

1. The command line writes the summary table. The report figure stays in the app for now and has no route.
2. A section that could not be measured has tier `pending` and reason code `not_measured`; it has no residual and no
   tier is ever inferred for it. A tier is always the one the measured `residual_um` earns under the project's limits,
   and any doubt about it (a check that disagrees, a nucleus check that could not run) is a reason on a section that
   needs review, never a different tier.
3. The project file is `tissuetie.toml` in the project folder, falling back to the user config folder.
4. A missing or unrecognised path answers `POST /api/projects/inspect` with a `Detection` whose `ready` is false and
   whose `problems` say why, not an HTTP error.
5. `reference` is null when the server cannot serve reference tiles under the stored transform. After a save the tiles
   must follow the new stored transform, or `reference` becomes null until they do.
6. A large cell table may be thinned. Thinning is spatially even, never the first n rows, and is reported through
   `X-Point-Count` against `X-Point-Total`, which the app shows.
7. Every exported transform file carries the limits it was measured against, the measurement kind and the package
   version (`limits`, `measurement_kind`, `tissuetie_version` above).

## Measurement fields

What a section's record carries after the measurement was corrected (`measurement.json` of a pair, and `result.measurement`
of `tissuetie.align`). The tier is a statement about the whole section. Every in-tissue window of the windows measured is
measured (it has an offset), inconclusive (no offset and no claim: the peak is ambiguous or nothing agrees beyond the
displaced copies) or not measurable (too few landmarks). A window fails a level only when it has an offset over the limit.
The tier needs `passed_share >= 0.9` at its level, a raw `covered_share >= 0.75` and a `largest_unread_share` of at most 0.15
(window routes; the nucleus and cell centroid routes), or `covered_share >= 0.5` and at least 0.8 of the layer's points on tissue
(the image-keypoint route, where a covered share below 0.86, a layer outline that differs from the area the matches cover or from
the tissue, are written to `cautions` and set no tier, and each caution that fires puts the section in `needs_review` with the
code `caution` and the caution's sentence, with its values, as the reason). The tier of the image-keypoint route verifies the
registration of the H&E image to the layer's own image, not where the layer's points sit in that image (`not_verified` says so);
a layer with no image of its own cannot get a tier by that route and is pending with a reason.
`reason` of a pending record is one sentence naming each failed condition with its value and need, the furthest from its
need first. A pending record whose search found no candidate that reaches a tier may still carry the best-ranked placement:
`kept` is true, `proposed_unverified` is true, `ranking` holds its evidence, `needs_review` carries "proposed_unverified" and
`reason` says the placement is proposed for review and not verified; the flag is set only when the placement is still pending on
the report windows. A stored record holds a tier or a pending reason, never both and never neither: a tier means no `pending` or
`proposed_unverified` code and no `reason`; `pending` means a `reason`. Each candidate in `search.candidates` carries its
`flexibility` (0 translation, 1 similarity, 2 affine, 3 warp), `covered_share` and `observed_p90_um`; the kept one is the
simplest that no more flexible one beats by more than the bootstrap noise of the windows both read, and a warp record may hold
`decay_um`, the distance from its nearest control at which its displacement reaches zero.

```
measurement = {
  "windows": "report" | "unseen" | "all" | "fit" | "select",  // which windows were measured; a published number is "report" for a fitted frame
  "route": "nucleus centroids" | "cell centroids" | "image keypoints",
  "limits_um": {"nucleus_level": 3, "tissue_level": 28},   // image-keypoint route: {"tissue_level": 28, "footprint_caution": 0.35 of the layer spacing, at least 28 and two raster pixels}
  "needs": {"covered_share": 0.75, "passed_share": 0.9, "largest_unread_share_max": 0.15},   // 0.5 and no unread limit on the image-keypoint route
  "cautions": [string],                         // image-keypoint route: checks that did not separate placed-right from displaced layers on real Visium data and set no tier
  "n_windows": integer, "n_measurable": integer,   // n_measurable: windows with enough landmarks (measured plus inconclusive)
  "n_measured": integer, "n_inconclusive": integer, "n_ambiguous": integer,   // n_ambiguous: inconclusive for a second separated peak
  "n_resolved_by_neighbours": integer,
  "neighbour_test": {"suspect": integer, "inconclusive": integer, "resolved_suspect": integer, "resolved_inconclusive": integer,
                     "unresolved_suspect": integer, "unresolved_inconclusive": integer, "untested": integer} | null,
  "covered_share": number,                       // measured over windows with enough landmarks
  "largest_unread_share": number, "largest_unread_windows": integer, "unread_share_all_pools": number,   // window routes: the largest 8-connected group of inconclusive windows over all three pools, as a share of the windows with enough landmarks; the tier allows 0.15
  "inconclusive_share": number,                  // inconclusive over windows with enough landmarks
  "passed_share": {"nucleus_level": number, "tissue_level": number},   // within the limit, over the measured windows
  "registration_error_um": {"median": number, "p90": number, "inconclusive_share": number, "reach_um": 40,
                            "p90_interval": [lo, hi], "median_interval": [lo, hi]},   // the tier compares p90 with the limits
  "scatter": {"median_um": number, "p90_um": number, "matched_share": number, "includes": string},   // per-nucleus, never sets a tier
  "comparison": {"median_um": number | null, "n_squares": integer, "square_um": 200, "name": string},   // median over 200 um squares of the median offset vector
  "cross_check": {"measured": boolean, "peak_offset_um": [dx, dy], "sharpness": number, "gap_um": number, "tolerance_um": 2,
                  "agrees": boolean},          // the detector-free haematoxylin profile; a disagreement is a flag, never a tier
  "flags": [string],                             // e.g. "cross_check_disagrees"
  "layer_footprint": {"against_matches": {"p90_um", "limit_um"}, "against_tissue": {"share_on_tissue", "outline_p90_um", "outline_limit_um", "ok", "outline_ok"}},   // image-keypoint route only
  "implied_frame": {"scale", "anisotropy", "turn_deg", "flag": boolean, "refused": boolean, "confirmed": boolean},   // image-keypoint route only
  "reason": string | null,                       // why the section is pending, carrying both shares
  "verified": string, "not_verified": string,    // plain words: what was and was not checked
  "window_map": [WindowEntry]
}

WindowEntry = {
  "x": integer, "y": integer, "size_um": 160,    // x * size_um is the left edge, y * size_um the top, in tissue micrometres
  "state": "measured" | "inconclusive" | "not_measurable",
  "n_points": integer,                           // landmarks of the layer in the window
  "offset_um": [dx, dy] | null,                  // the window's systematic offset vector (image minus layer), null unless measured
  "length_um": number | null,
  "passed_nucleus_level": boolean, "passed_tissue_level": boolean,
  "report": boolean,                             // a REPORT window: the windows the published number comes from
  "set": "fit" | "select" | "report",            // the window's set; the map lists every in-tissue window of the three sets, and only "report" windows set the tier's numbers
  "pool": integer | null,                        // sparse windows measured together share a pool
  "resolved_by_neighbours": boolean,             // measured at the neighbours' median offset after a spurious or missing peak
  "reason": string | null                        // why a window that is not measured is not
}
```

Changed keys of the alignment payload and of `result`: `residual_p90_um` is the observed 90th percentile over windows of the
window offset length (it was a modelled value); `residual_p50_um` is the observed median; `coverage_share` is renamed
`covered_share`; `excess_over_null`, `excess_bar`, `p90_model` and `match_radius_um` are gone; new: `measurement`,
`covered_share`, `inconclusive_share`, `n_measured`, `n_inconclusive` (was `n_failed`), `n_resolved_by_neighbours`, `neighbour_test`, `passed_share_nucleus_level`, `passed_share_tissue_level`, `registration_error_um` (no `p90_at_or_beyond_reach`; no censored 40 um is ever shown: `censored` is true only for cell centroids), `scatter_median_um`,
`scatter_p90_um`, `n_blocks`, `censor_reason` (cell centroids only); `uncertainty` gains `block_windows`; `tissue` gains `share_on_tissue`,
`layer_spacing_um`, `outside_p90_um`, `outline_used_share`, `outline_used_min`, `inconclusive` and `measured` (the outline is
compared only where the layer could have covered it; below `outline_used_min` the check is inconclusive, not failed); `search` has `select` and `start_select` (were `held_out`, `start_held_out`),
`orientation_ambiguity`, `windows` (which windows were fit, select and report) and `shares_not_lower`; `keypoints.kept`
gains `covered_share`, `passed_share`, `footprint`, `scale`, `reason` and `window_map`.

`quality` of the section detail is built from the stored `measurement`: `orientation` (`rotation_deg`, `mirrored`, `basis`,
`best`, `second_best`, `ratio`, `ambiguous`), `pixel_size` (`declared_um_per_px`, `implied_um_per_px`, `flag`, `refused`),
`error_stats` (`per_point` is the nucleus scatter, not the tier number; `systematic_offset` is the 200 um square
statistic), `covered_share`, `passed_share`, `registration_error` (`median_um`, `p90_um`, `p90_interval_um`,
`median_interval_um`), `cross_check`, `reason`, `verified` and `not_verified`. `GET .../residual_map` answers
`{"window_um", "min_points", "extent_um", "windows"}` where each window carries the `WindowEntry` fields beside `n`
(`median_um` and a constant `held_out` are gone: the window's offset is `offset_um` and its length `length_um`); `capabilities.residual_map` is true and the row's
`has_residual_map` is true when the stored record has a `window_map`. The map lists every in-tissue window that holds landmarks, fit, select and report; `set` names the set and `report` is true on the report windows only, so the covered and passed shares and the registration error read from the map's report windows equal the stored numbers, and the unread area of the whole section can be read from the map.
