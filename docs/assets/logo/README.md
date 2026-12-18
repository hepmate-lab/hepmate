# HEPmate logo files

Mark: two fermion lines joined by a wavy boson (a t-channel exchange, shaped like an "H"). Colours: navy `#14213D`,
light `#F3F4F6`, orange `#D9661F` (on white backgrounds the files use the darker `#BF540F`, 4.7:1 contrast instead
of 3.6:1).

- `hepmate-logo-light.svg`, `hepmate-logo-dark.svg`: mark + wordmark, transparent background (use the light one
  on light backgrounds and the dark one on dark backgrounds, e.g. with `<picture>`).
- `hepmate-logo-light.pdf`: vector version for the LaTeX manual and the paper.
- `hepmate-mark-light.svg`, `hepmate-mark-dark.svg`: colour mark only; `hepmate-mark-512.png`: 512 px PNG.
- `hepmate-icon-512.png`: app-icon version (navy tile), same design as the favicon.
- Runtime files (single-ink mark with `currentColor`, favicon) live in `hepmate/data/logo/`. The single-ink mark
  and the favicon are simplified (no arrowheads, heavier strokes) so that they hold up at 16-36 px.

The wordmark is set in Space Grotesk (SIL Open Font License 1.1) and converted to outlines, so no font is needed.
