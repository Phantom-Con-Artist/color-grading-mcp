# Roadmap

Where Color Grading MCP is going, based on how photo grading is done in tools such as Lightroom, darktable and DaVinci Resolve. Priorities are suggestions; open an issue to argue for a different order.

Track the work in the [open issues](https://github.com/Phantom-Con-Artist/color-grading-mcp/issues).

**Where we are.** Seven tools (`inspect_image`, `create_grade`, `update_grade`, `render_preview`, `compare_grades`, `measure_region`, `export_image`), versioned recipes with correction and creative grading stages, and full-resolution measurements.

## 1. Measurement (highest priority)

Preview and comparison reports include luma and per-channel statistics, RGB parade and Lab vectorscope data, and working-space and output-profile gamut percentages. `measure_region` reports Lab, LCh, neutral drift, and deviation from a conventional skin-tone line, with CIEDE2000 when a second revision is supplied.

## 2. Grading controls

The `correct` stage applies exposure, relative temperature and tint, and output black and white points. The `grade` stage applies pivoted contrast, the luminance curve, three-way and global color wheels with blend and balance, eight OKLCh hue bands, and saturation. Both stages run on the developed linear Rec.709 image. The server supports existing flat recipes and tool inputs. See the [grading controls](superpowers/specs/2026-12-15-aim-mcp-design.md#grading-controls).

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
- Tests for corrupt input.

## 6. Later

- ColorChecker camera profiles (for example via DCamProf).
- Local masks.
- Video: shot-level grades, keyframes and temporal checks.
