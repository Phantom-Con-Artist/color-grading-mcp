<p align="center">
  <img src="assets/banner.svg" alt="Color Grading MCP — Photo grades you can preview, measure, and revise" width="100%">
</p>

<p align="center">A local Model Context Protocol server that lets agents grade RAW photos, JPEGs, and TIFFs with editable recipes and measurable previews.</p>

<p align="center">
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-2b766f"></a>
  <a href="#tools"><img alt="MCP server over stdio" src="https://img.shields.io/badge/MCP-server-3c697b"></a>
  <a href="#quick-start"><img alt="Python 3.x" src="https://img.shields.io/badge/Python-3.x-3c697b"></a>
  <a href="#quick-start"><img alt="Linux / Fedora" src="https://img.shields.io/badge/Linux-Fedora-3c697b"></a>
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-2b766f"></a>
  <a href="CODE_OF_CONDUCT.md"><img alt="Code of Conduct" src="https://img.shields.io/badge/Code%20of%20Conduct-Contributor%20Covenant-7b5a3b"></a>
</p>

## Why it exists

A grading brief often takes several passes. Color Grading MCP gives agents a way to turn that brief into a saved recipe, render the result, and check what changed. You can compare candidates, branch from an earlier revision, and choose which grade to export while keeping the source photo intact.

## Features

- **Inspect the source.** Read dimensions, camera metadata, and detected profiles, with any input color-space assumption called out.
- **Grade in linear Rec.709.** Adjust exposure in stops, relative temperature and tint, saturation, and a piecewise-linear luminance curve.
- **Review with measurements.** Get sRGB JPEG previews with full-resolution histograms, clipping percentages, and luma percentiles. Compare revisions side by side and measure CIEDE2000 color differences in named regions.
- **Keep an edit history.** Save each change as its own JSON revision and use any earlier revision as the parent of a new grade.
- **Export with provenance.** Write an 8-bit JPEG or 16-bit TIFF with an embedded sRGB or Adobe RGB (1998) ICC profile and a JSON sidecar containing the recipe, render engine versions, and profile digest.

## How it works

```mermaid
flowchart LR
    Inspect["inspect_image"] --> Create["create_grade"]
    Create --> Preview["render_preview"]
    Preview --> Review["Read scopes / compare_grades"]
    Review --> Update["update_grade"]
    Update -. Recheck .-> Preview
    Update --> Export["export_image"]
```

The server returns scopes with each preview. To use `compare_grades`, supply two revisions of the same source. Once you choose a revision, export it by ID. See the [AIM design notes](docs/superpowers/specs/2026-12-15-aim-mcp-design.md) for the rendering and measurement conventions.

## Tools

| Tool | What it does | Key parameters |
| --- | --- | --- |
| `inspect_image` | Reports source metadata, backend, color interpretation, and the grade control schema. | `path` |
| `create_grade` | Saves a new recipe with the supplied controls and defaults. | `path`, optional `params` and `output_profile` (defaults to `sRGB`) |
| `render_preview` | Returns an sRGB JPEG and a JSON report with full-resolution scopes. | `revision_id`, optional `max_size` (default `1024` px on the longest side) |
| `compare_grades` | Returns a side-by-side JPEG and right-minus-left clipping and percentile deltas, with optional regional color differences. | `left_revision_id`, `right_revision_id`, optional `max_size` (default `768` px per image) and `regions` |
| `update_grade` | Applies a partial control patch and saves a new revision linked to its parent. | `revision_id`, optional `params` and `output_profile` |
| `export_image` | Writes a JPEG or TIFF and its companion `<filename>.json` in an existing directory. Both paths must be new. | `revision_id`, `destination`, optional `output_profile` (defaults to the recipe profile) |

`params` accepts `exposure`, `temperature`, `tint`, `saturation`, and `tone_curve`. On update, supply the complete point array to replace a curve. Each entry in `regions` is a named rectangle with normalized `x`, `y`, `width`, and `height`. Preview sizes range from 64 to 1600 pixels. The [server](aim_mcp/server.py) and [control definitions](aim_mcp/controls.py) define the full interface.

## Quick start

### 1. Install dependencies on Fedora

From an existing checkout, install the server dependencies. The launcher uses Fedora's `/usr/bin/python3` and loads the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk#installation) from the user site.

```bash
sudo dnf install rawtherapee perl-Image-ExifTool colord lcms2 OpenColorIO \
  python3-openimageio python3-numpy python3-scikit-image python3-opencv python3-pip
/usr/bin/python3 -m pip install --user mcp
/usr/bin/python3 -c 'import mcp, numpy, skimage, cv2, OpenImageIO, PyOpenColorIO'
```

### 2. Connect Claude Code

Start `claude` from the repository root. The checked-in [`.mcp.json`](.mcp.json) registers `aim` over stdio through `./aim-mcp`. Approve the project server when prompted and use `/mcp` to check the connection.

For a user-scoped registration available in other projects, run this from the repository root. Use absolute image and export paths when working from another project. Relative paths resolve from the server process's working directory. [Claude Code MCP setup](https://code.claude.com/docs/en/mcp)

```bash
claude mcp add --transport stdio --scope user aim -- "$PWD/aim-mcp"
```

### 3. Try a sample

Download `backlit-ice.ARW` from the [CC0 sample sources](samples/raw/README.md) and save it as `samples/raw/backlit-ice.ARW`. When you have all five samples, run `sha256sum -c SHA256SUMS` from `samples/raw/` to verify them.

> Inspect `samples/raw/backlit-ice.ARW` with AIM. Make a neutral baseline and a second grade that keeps detail in the bright ice. Render both, show the side-by-side comparison, and report the highlight clipping percentage and 99th-percentile luma for each. Wait for me to choose a revision before exporting.

## Example agent session

| Step | Tool call and result |
| --- | --- |
| Inspect | `inspect_image` on `samples/raw/backlit-ice.ARW` reports ARW and an automatic RawTherapee camera profile assumption. |
| Draft | `create_grade` saves a baseline. The agent uses the returned revision ID to call `render_preview`. |
| Refine | `update_grade` with `{"exposure": -0.35}` creates a second revision. The agent previews it and calls `compare_grades` with the baseline on the left and the darker grade on the right. |
| Review | The agent presents both previews and reads the highlight clipping percentages from the comparison report. |
| Export | After the user chooses the second revision, `export_image` to `./ice-grade.tif` in the repository root writes the TIFF and `ice-grade.tif.json` if both paths are available. |

## Recipe format

Recipes are stored as `grades/<image-stem>/rev-N.json` under the repository root. Set `AIM_GRADES_DIR` to change the store. Each revision records its parent, source path and SHA-256, input color interpretation, engine versions, working space, display transform, output profile, and grade parameters. The server checks the source digest at render time.

This excerpt shows the parameters and color settings saved by a default `create_grade` call.

```json
{
  "schema_version": 1,
  "parent_revision_id": null,
  "working_space": "Linear Rec.709 (sRGB)",
  "display_transform": "sRGB transfer (D65), AIM v1",
  "output_profile": "sRGB",
  "params": {
    "exposure": 0,
    "temperature": 0,
    "tint": 0,
    "saturation": 1,
    "tone_curve": [{"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 1.0}]
  }
}
```

<a name="local-toolchain"></a>

## Supported tools and backends

| Tool or backend | Role |
| --- | --- |
| RawTherapee | The server develops camera RAWs with a generated PP3 and a 16-bit TIFF intermediate. |
| OpenImageIO | The server decodes JPEG/TIFF sources and RAW intermediates, and writes JPEG/TIFF exports. |
| ExifTool | The server reads file type, camera metadata, and embedded profile descriptions. |
| LittleCMS, OpenColorIO, colord ICC profiles | The server handles ICC conversion with LittleCMS, the sRGB transfer with OpenColorIO, and output profiles from colord. |
| NumPy, OpenCV, scikit-image | The server applies grade controls and computes scopes with NumPy, resizes and encodes previews with OpenCV, and measures regional color differences with scikit-image. |
| darktable, FFmpeg/ffprobe, G'MIC, GEGL, libvips, ImageMagick, GraphicsMagick, Hugin, Enblend/Enfuse | Companion CLI tools available through `grade-tool` when installed. The six MCP tools use the server dependencies above. |

Install the companion tools and color CLI utilities for the full [local toolchain](TOOLCHAIN.md). Run `grade-tool` from the repository root or a subdirectory.

```bash
sudo dnf install darktable OpenImageIO-utils OpenColorIO-tools ffmpeg-free \
  gmic gegl04-tools vips-tools ImageMagick GraphicsMagick hugin enblend
./grade-tool check
```

## Project layout

| Path | Contents |
| --- | --- |
| [`aim-mcp`](aim-mcp), [`.mcp.json`](.mcp.json) | Stdio launcher and Claude Code project registration |
| [`aim_mcp/`](aim_mcp/) | MCP tools, controls, recipes, image adapters, color transforms, and preview analysis |
| [`grade-tool`](grade-tool), [`TOOLCHAIN.md`](TOOLCHAIN.md) | Local CLI launcher and toolchain guide |
| [`tests/`](tests/) | Stdio workflow and color pipeline tests |
| [`samples/raw/`](samples/raw/README.md) | Download sources and checksums for five CC0 camera RAWs |
| [`docs/`](docs/), [`assets/`](assets/) | Design and licensing notes, plus the project mark and banner |

## Roadmap

- **Masks.** Add local adjustments to the still-image grading workflow.
- **Video.** Reuse recipe history, previews, and color management. Start with FFmpeg/ffprobe, shot-level grades, and reference-frame previews, then add keyframes, tracked masks, and temporal consistency checks.

## Testing

Install `python3-pytest` on Fedora and place the [backlit ice sample](samples/raw/README.md) at `samples/raw/backlit-ice.ARW`. From the repository root, run the suite with the system interpreter so it can use the Fedora image bindings.

```bash
sudo dnf install python3-pytest
/usr/bin/python3 -m pytest -v
```

The suite exercises the RAW preview and comparison workflow over stdio, checks a synthetic neutral ramp and saturated patches, and covers ICC-tagged export.

## Contributing

Pull requests are welcome. See the [contributing guide](CONTRIBUTING.md) for setup, bug reports, and pull request expectations.

## Code of Conduct

Project participation follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

The server is licensed under the GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`). External tools retain their upstream licenses. See the [license text](LICENSE), [licensing notes](docs/LICENSING.md), and [third-party notices](THIRD_PARTY_NOTICES.md).
