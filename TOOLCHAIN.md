# Toolchain and scaffold

Agentic Color Grading includes a local CLI launcher, five camera RAW test files, and the AIM photo-grading MCP server. AIM uses system Python with the MCP SDK, RawTherapee, ExifTool, and the colord ICC profiles.

| Path | What is available |
| --- | --- |
| [README.md](README.md) | Product idea, photo workflow, video roadmap, Fedora setup, and licensing plan |
| [grade-tool](grade-tool) | Project launcher for the installed CLI tools and Fedora's Python interpreter |
| [aim-mcp](aim-mcp) | Stdio launcher for the AIM server in `aim_mcp/` |
| [samples/raw/](samples/raw/README.md) | Five full-resolution CC0 camera RAWs in ARW, NEF, and DNG, with sources and [checksums](samples/raw/SHA256SUMS) |

## Run from the project directory

```bash
./grade-tool check
./grade-tool gmic version
./grade-tool python3 -I -c 'import numpy, skimage, cv2, OpenImageIO, PyOpenColorIO'
```

The launcher accepts commands from the project directory and its subdirectories. It uses `PATH` for CLI binaries and `/usr/bin/python3` for Fedora's installed Python modules. `check` reports binary paths and verifies that NumPy, scikit-image, and OpenCV import. The Python command above also checks the two color and image bindings.

## Available tools

| Area | Tools | Project use |
| --- | --- | --- |
| RAW development | `rawtherapee-cli`, `darktable-cli` | Develop camera RAWs with PP3 profiles, or replay darktable XMP edits and styles. |
| Color transforms | `ocioconvert`, `ociobakelut`, `PyOpenColorIO` | Apply managed transforms and bake LUTs. The built-in `studio-config-v2.2.0_aces-v1.3_ocio-v2.4` validated on this laptop. |
| Format and metadata | `oiiotool`, `OpenImageIO`, `exiftool`, `ffprobe` | Inspect formats, dimensions, profiles, camera metadata, and video stream tags. ExifTool is available directly on `PATH`. |
| Image filters | `gmic`, `gegl` | Denoise, modify local contrast, sharpen, and compose reusable filter chains. |
| Preview and comparison | `vips`, `magick`, `gm` | Resize, crop, composite, and generate contact sheets or visual differences. |
| Alignment and fusion | `align_image_stack`, `enblend`, `enfuse` | Align bracketed photos, blend seams, and fuse exposures. |
| Scientific analysis | NumPy (`numpy`), scikit-image (`skimage`), OpenCV (`cv2`) | Compute percentiles and clipping, measure color differences, align references, and build masks. |
| Video grading and scopes | `ffmpeg` | Curves, color balance, 3D LUTs, waveform, vectorscope, and signal statistics. Local tests ran the scopes and signal statistics on synthetic color bars. |

All five RAW fixtures rendered successfully in darktable. A separate smoke check ran a synthetic image through G’MIC, GEGL, and libvips, then read the result with OpenCV and ran a color difference calculation with scikit-image.

## AIM MCP components

| Component | First behavior |
| --- | --- |
| Asset inspection | Report source format, dimensions, camera metadata, and detected color profile. Flag any input color-space assumption. |
| Grade recipe | Save typed edit parameters, source identity, engine version, working space, and display transform in an editable revision. |
| Preview adapter | Render each candidate through the selected backend. Return an image and the recipe revision that produced it. |
| Measurement and comparison | Return side-by-side previews, clipping, percentiles, and optional region measurements. Record the color space and transform stage for every measurement. |
| Export | Render a chosen revision with the requested output profile and retain the original input file. |

Use `samples/raw/backlit-ice.ARW` for the first end-to-end check. Render two candidates with the same display transform, compare highlight clipping and tonal separation, and return the previews with their measurements. Add a known neutral ramp and saturated patches to test color transforms independently of a photo. For video, reuse the recipe and measurement structure and add shot ranges, keyframes, and temporal checks.
