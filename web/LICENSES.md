# Licences of what the front end uses

Every package below is installed from the npm registry under a permissive open-source licence. Nothing is fetched from the internet while the app runs: there are no web fonts (the interface uses the system font stack), no CDN scripts and no analytics. Versions are the ones pinned in `pnpm-lock.yaml`.

## Shipped in the built app (runtime)

These are bundled into `dist/`. Direct dependencies are marked.

| Package | Version | Licence | Direct |
| --- | --- | --- | --- |
| @babel/runtime | 7.29.17 | MIT |  |
| @types/raf | 3.4.3 | MIT |  |
| atob | 2.1.2 | (MIT OR Apache-2.0) |  |
| base64-arraybuffer | 1.0.2 | MIT |  |
| btoa | 1.2.1 | (MIT OR Apache-2.0) |  |
| canvg | 3.0.11 | MIT |  |
| clsx | 2.1.1 | MIT | yes |
| core-js | 3.51.0 | MIT |  |
| css-line-break | 2.1.0 | MIT |  |
| cssesc | 3.0.0 | MIT |  |
| dompurify | 2.5.9 | (MPL-2.0 OR Apache-2.0) |  |
| fflate | 0.8.4 | MIT |  |
| font-family-papandreou | 0.2.0-patch2 | MIT |  |
| html2canvas | 1.4.1 | MIT |  |
| js-tokens | 4.0.0 | MIT |  |
| jspdf | 2.5.2 | MIT | yes |
| loose-envify | 1.4.0 | MIT |  |
| lucide-react | 0.555.0 | ISC | yes |
| performance-now | 2.1.0 | MIT |  |
| raf | 3.4.1 | MIT |  |
| react | 18.3.1 | MIT | yes |
| react-dom | 18.3.1 | MIT | yes |
| regenerator-runtime | 0.13.11 | MIT |  |
| rgbcolor | 1.0.1 | MIT |  |
| scheduler | 0.23.2 | MIT |  |
| specificity | 0.4.1 | MIT |  |
| stackblur-canvas | 2.7.0 | MIT |  |
| svg-pathdata | 6.0.3 | MIT |  |
| svg2pdf.js | 2.7.0 | MIT | yes |
| svgpath | 2.7.2 | MIT |  |
| tailwind-merge | 2.6.2 | MIT | yes |
| text-segmentation | 1.0.3 | MIT |  |
| utrie | 1.0.2 | MIT |  |

dompurify and the two `atob`/`btoa` packages are dual licensed; the permissive option (Apache-2.0 or MIT) applies. They come in through jspdf and svg2pdf.js, which draw the report PDF in the browser.

## Build and test tooling (not shipped)

| Package | Licence | Used for |
| --- | --- | --- |
| vite, @vitejs/plugin-react-swc | MIT | dev server and build |
| @swc/core | Apache-2.0 | compiling TypeScript and JSX |
| typescript | Apache-2.0 | type checking |
| tailwindcss, postcss, autoprefixer | MIT | styles |
| vitest, jsdom | MIT | unit tests |
| @testing-library/react, @testing-library/jest-dom | MIT | component test helpers |
| playwright-core | Apache-2.0 | taking screenshots with `scripts/screenshots.mjs` and `scripts/interact.mjs` against the locally installed browser; it downloads nothing here |
| @types/node, @types/react, @types/react-dom | MIT | type definitions |

The rest of the dev tree is 293 MIT packages in total plus the few others listed here: Apache-2.0 (aria-query, didyoumean, ts-interface-checker, xml-name-validator, baseline-browser-mapping, @swc/counter, @swc/types), BSD-3-Clause (abab, source-map-js, tough-cookie), BSD-2-Clause (entities, webidl-conversions), ISC (anymatch, electron-to-chromium, fastq, glob-parent, picocolors, saxes, siginfo), BlueOak-1.0.0 (graceful-fs) and CC-BY-4.0 (caniuse-lite, browser support data used by autoprefixer).

## The fixture server

`web/dev/` uses only Node built-ins and has no npm dependencies. Its stand-in images were produced from public research results and are described in `web/dev/README.md`.

## Code copied from LungChat

The correction, matrix, landmark, coordinate and tile-pyramid helpers and the request hook are copied from the LungChat repository with targeted edits. LungChat is the same author's project.

## Not used

No icon, font, image or map tiles are taken from another site. Icons are from lucide-react (ISC).
