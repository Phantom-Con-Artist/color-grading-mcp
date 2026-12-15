# Roadmap

Where Color Grading MCP is going, based on how photo grading is done in tools such as Lightroom, darktable and DaVinci Resolve. Priorities are suggestions; open an issue to argue for a different order.

Track the work in the [open issues](https://github.com/Phantom-Con-Artist/color-grading-mcp/issues).

**Where we are:** six tools (`inspect_image`, `create_grade`, `update_grade`, `render_preview`, `compare_grades`, `export_image`), versioned recipes, exposure, white balance, saturation and one luminance tone curve, a luma histogram with percentiles and clipping, and CIEDE2000 region comparison.

## 1. Measurement (highest priority)

The measurement loop is what makes an agent's grading checkable, so it comes first.

- RGB parade and vectorscope data, plus per-channel statistics.
- A `measure_region` tool: Lab, hue and chroma of a patch, and neutral-patch drift.
- Skin-tone line deviation for a chosen region.
- Out-of-gamut pixel percentage.

## 2. Grading controls

- Contrast with black and white points.
- Three-way color wheels (shadows, midtones, highlights) with blend and balance.
- HSL per hue.
- A `correct` stage (exposure, white balance) kept separate from the creative `grade` stage.

## 3. Scene-referred display

- A selectable view transform (sigmoid first, then filmic or AgX) instead of a bare sRGB transfer.
- A wider working space.
- Display P3 output and a soft-proof gamut warning.

## 4. Workflow

- `list_revisions` and `diff_grades`, so an agent can find and compare revisions.
- A preview cache. RAW is currently re-developed on every preview.
- `.cube` LUT export (and import).
- `apply_to_set` for batch consistency, and `match_reference` for reference-image matching.

## 5. Project hygiene

- `pyproject.toml` and pinned dependencies.
- CI that runs tests on synthetic images, so it needs no RAW downloads.
- Portable ICC profile lookup (no hardcoded `/usr/share/color` paths).
- A documented `pytest` setup and more tests: bad parameters, a changed source file, corrupt input.

## 6. Later

- ColorChecker camera profiles (for example via DCamProf).
- Local masks.
- Video: shot-level grades, keyframes and temporal checks.
