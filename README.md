# Color Grading MCP

> Let AI agents grade photos with real tools: an MCP server for RAW development, color grading, previews, measurements and export.

A local Model Context Protocol (MCP) server for professional photo color grading, with video support planned. An agent takes a creative brief or reference image, inspects the source, proposes an editable grade, renders a preview, and refines the grade against the preview and scopes. A photographer can compare versions and export a chosen revision. Each export records the recipe and engine version so the work can be reproduced.

The [toolchain guide](TOOLCHAIN.md) lists the local dependencies. The [AIM v1 design](docs/superpowers/specs/2026-12-15-aim-mcp-design.md) records how recipes, rendering, and measurements fit together.

## Photo workflow

1. Call `inspect_image` with a RAW, JPEG, or TIFF path to see camera metadata, the detected profile, the input color-space assumption, and the backend control schema.
2. Call `create_grade` with the source path and optional `params`. Pass exposure in stops, relative temperature and tint, saturation as a multiplier, and a tone curve as an array of `{"x": ..., "y": ...}` points.
3. Pass the returned `revision_id` to `render_preview` for an sRGB JPEG and full-resolution scopes. Use `update_grade` with a partial parameter patch to save a new revision. Choose an earlier revision ID for undo or to branch from it.
4. Call `compare_grades` with the left and right revision IDs. Pass named `regions` as normalized `x`, `y`, `width`, and `height` rectangles for CIEDE2000 measurements.
5. Call `export_image` with a revision and a new `.jpg` or `.tif` path in an existing directory. Choose `sRGB` or `Adobe RGB (1998)`. The server embeds the profile and writes a companion `<filename>.json` with the recipe and engine versions.

Recipes live in `grades/<image-stem>/rev-N.json`. Set `AIM_GRADES_DIR` to use a different store. Relative image and export paths resolve from the server process's working directory. Absolute paths work from any client working directory.

## Claude Code setup

Start Claude Code from the repository root. The checked-in [project MCP configuration](.mcp.json) registers `aim` using the `./aim-mcp` stdio launcher. Approve the project MCP server when Claude Code prompts and check its connection with `/mcp`. For a registration that works from another working directory, use the launcher's absolute path.

The launcher uses `/usr/bin/python3` and adds its user-site path explicitly for the MCP SDK. Confirm the dependencies and run the tests with system Python.

```bash
/usr/bin/python3 -c 'import mcp, numpy, skimage, cv2, OpenImageIO, PyOpenColorIO'
/usr/bin/python3 -m pytest -v
```

## Video roadmap

Reuse the recipe history, preview workflow, and color management. Use FFmpeg and ffprobe for decoding, encoding, and media inspection. Add shot-level grades and reference-frame previews first, then keyframes, tracked masks, and temporal consistency checks.

## Local toolchain

The tools are installed at the laptop level. Use `grade-tool` from this project directory or one of its subdirectories. The launcher resolves CLI tools from `PATH` and uses Fedora's `/usr/bin/python3` for the system Python packages. The installed binaries remain available directly elsewhere on the laptop.

| Tool | Project role |
| --- | --- |
| [RawTherapee](https://rawpedia.pixls.us/command-line_options/) | Camera RAW development and scripted PP3 profiles |
| [darktable](https://docs.darktable.org/usermanual/development/en/special-topics/program-invocation/darktable-cli/) | XMP sidecar edits and reusable styles |
| [OpenImageIO](https://openimageio.readthedocs.io/en/stable/oiiotool.html) | Image inspection, format conversion, and processing |
| [OpenColorIO](https://opencolorio.readthedocs.io/en/stable/guides/using_ocio/tool_overview.html) | Managed color transforms and LUT generation |
| [FFmpeg and ffprobe](https://ffmpeg.org/documentation.html) | Video and audio handling, metadata, and filters |
| [G’MIC](https://gmic.eu/tutorial/command_guide.html) | Denoise, local contrast, sharpening, and custom filters |
| [GEGL](https://www.gegl.org/commandline.html) | Floating-point operation graphs for compositing and filters |
| [libvips](https://www.libvips.org/API/current/using-the-cli.html) | Batch thumbnails, resampling, and compositing |
| [ImageMagick](https://imagemagick.org/command-line-options/) and [GraphicsMagick](https://www.graphicsmagick.org/) | Cropping, contact sheets, differences, and image conversion |
| [Hugin](https://hugin.sourceforge.io/releases/0.7.0/en.shtml), [Enblend and Enfuse](https://packages.fedoraproject.org/pkgs/enblend/enblend/) | Align brackets, blend seams, and fuse exposures |
| [NumPy](https://numpy.org/), [scikit-image](https://scikit-image.org/docs/stable/api/skimage.color.html), and [OpenCV](https://opencv.org/about/) | Statistics, color difference, image alignment, masks, and tracking |

On Fedora, install the toolchain with the following packages. An existing FFmpeg installation that provides `ffmpeg` and `ffprobe` can also be used.

```bash
sudo dnf install darktable rawtherapee OpenImageIO-utils OpenColorIO-tools ffmpeg-free \
  gmic gegl04-tools vips-tools ImageMagick GraphicsMagick hugin enblend \
  python3-numpy python3-scikit-image python3-opencv python3-openimageio \
  OpenColorIO perl-Image-ExifTool colord python3-pytest
```

```bash
cd ~/Development/agentic-color-grading
./grade-tool check
./grade-tool oiiotool --help
./grade-tool rawtherapee-cli --help
./grade-tool ffmpeg -version
./grade-tool gmic version
./grade-tool python3 -I -c 'import numpy, skimage, cv2'
```

## RAW test images

The [sample set](samples/raw/README.md) contains full-resolution CC0 camera originals for testing shadow recovery, highlight roll-off, color casts, fine detail, and tone. The sample README records the original sources and how to verify the downloads.

## License

The server is licensed under the [GNU AGPL v3.0 or later](LICENSE). The external tools keep their upstream licenses. See [docs/LICENSING.md](docs/LICENSING.md) for the compatibility check and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for notices. Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
