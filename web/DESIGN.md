# Design of the review app

Tokens live in `src/index.css` (HSL triples, light and dark) and are mapped in `tailwind.config.js`. No component
holds a colour, radius or shadow of its own.

## Rules adopted

- Neutral greys carry the interface. One accent (blue-grey, hue 212) marks the primary action, links, focus and the
  active tab. No gradients, glow or tinted cards.
- Status colour appears only where status is the content: the four tiers. Each tier has its own hue and lightness and
  always carries its words and its mark (three, two, one or no filled dots). Badges are outlined, never filled.
- Data colour is separate from interface colour: points on tissue use the `--pt-*` tokens, the residual map uses
  one sequential scale (`--seq-0..5`, cividis-derived, perceptually uniform, colour-blind safe) that runs the same way
  in both themes (yellow is a small offset, dark blue a large one). The map is drawn on a light plate (`--map-*`) in
  both themes, its colour bar and key sit outside the picture, and a window is measured (coloured, with a thin
  lighter outline when it is a report window), inconclusive (hatched, never coloured, so it never reads as good or
  bad) or not measurable (empty). The edge of the largest connected unread area is a heavy line.
- Measured lengths show three significant figures; limits and diameters are shown exactly. A record's `reason`,
  `verified`, `not_verified` and `cautions` are shown as given, once. A placement that reached no tier carries the
  dashed tag "Proposed, not verified" beside its tier.
- Shape: radius 4 px for controls, 6 px for panels, 1 px borders, one shadow (`--shadow-float`) only for dialogs and
  the batch bar. Pills only for tier badges. No card inside a card.
- Layout: left-aligned, one page title and one primary action per screen, lists of sections are a table, the picture
  gets the width on Review, controls are grouped by task with plain labels.
- Type: system sans plus system monospace for ids and paths, tabular figures for numbers, sentence case, three sizes
  at most per screen (`text-lg` title, `text-sm` body, `text-xs` notes). No decorative icons or emoji; icons remain
  only where they act (zoom, fit, remove, close, status, spinner).
- Motion: only spinners and the focus ring; `prefers-reduced-motion` switches them off. No hover lift.

## Palette (HSL, contrast on the surface it sits on)

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| background / surface / sunken | 220 14% 96% / 0 0% 100% / 220 13% 93% | 220 12% 9% / 220 11% 13% / 220 12% 7% | page, panels, wells |
| foreground / muted / subtle | 220 22% 12% / 220 10% 32% / 220 8% 38% | 220 12% 92% / 220 8% 72% / 220 7% 64% | text, secondary, notes |
| border / border-strong | 220 12% 85% / 220 8% 50% | 220 9% 22% / 220 8% 46% | panel edges / control edges |
| accent / accent-soft | 212 50% 34% / 212 40% 94% | 212 75% 68% / 212 30% 18% | action, link, focus, selection |
| tier-cell | 180 80% 26% | 175 45% 56% | Cell-accurate |
| tier-spot | 260 50% 42% | 260 80% 78% | Tissue-accurate |
| tier-region | 34 100% 31% | 38 85% 58% | Region only |
| tier-pending, danger | 0 65% 30%, 0 60% 36% | 0 78% 70%, 0 80% 70% | Not usable yet, errors |

## Measured contrast (WCAG ratio, `/tmp` script on the final tokens; limits 4.5 text, 3 boundaries)

Light / dark: foreground on surface 17.0 / 13.5; muted on surface 8.2 / 8.0; subtle on page 5.9 / 7.0; accent on
surface 7.8 / 6.7; accent text on accent 7.8 / 7.6; tier-cell on surface 5.3 / 7.6 and on page 4.9 / 8.5; tier-spot
8.5 / 7.0; tier-region on surface 5.4 / 8.3 and on page 4.9 / 9.2; tier-pending 10.2 / 5.9; border-strong on surface
4.2 / 3.4 and on page 3.8 / 3.8. Tier hues, smallest pairwise colour difference (Lab dE, Machado simulation, light):
37 normal, 28 deuteranopia, 34 protanopia, 21 tritanopia; dark: 55, 33, 21, 25.

## Data colour on tissue

Candidate point colours were compared against pink and purple H&E by Lab dE on a real screenshot. Luminance contrast
cannot separate them (all 1.1 to 1.9 against pink). By dE, yellow and orange are the most visible, magenta
(the current default, a server setting) and green the least. The default stays the server's `overlay.colour`.

## Sources (read 11 December 2026)

- Primer, colour usage and data visualization: https://primer.style/product/getting-started/foundations/color-usage/ and
  https://primer.style/product/ui-patterns/data-visualization/ (status colour only for status, never colour alone).
- Carbon, colour usage: https://carbondesignsystem.com/elements/color/usage/ (neutral first, one interactive colour).
- US Web Design System, colour tokens: https://designsystem.digital.gov/design-tokens/color/overview/ (contrast by
  token grade).
- Elastic UI, dashboard practice: https://eui.elastic.co/docs/dataviz/dashboard-good-practices/ (few colours, labels).
- Lists of generic interface tells used for the audit: pixelslop ai-slop-patterns
  (https://cdn.jsdelivr.net/npm/pixelslop@0.3.8/dist/skill/resources/ai-slop-patterns.md),
  https://world.hey.com/kostac/spot-the-slop-a-ui-designer-s-guide-to-fixing-ai-defaults-4c448c9c,
  https://capitalandcompute.net/blog/fix-ai-slop-design/, and the "How to detect AI slop" wiki of
  https://github.com/Laith0003/ux-skill.
- QuPath first steps, for what a slide viewer shows by default: https://qupath.readthedocs.io/en/stable/docs/tutorials/first_steps.html
  (napari and Polaris pages could not be read).
