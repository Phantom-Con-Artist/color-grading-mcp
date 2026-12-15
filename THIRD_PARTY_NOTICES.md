# Third-party notices

This project's own code is licensed under the [GNU AGPL v3.0 or later](LICENSE). It does **not** include the source or binaries of the tools below. It runs the tools installed on the user's machine as separate programs or imports their Python bindings. Each tool belongs to its authors and stays under its own license.

License identifiers are SPDX expressions taken from Fedora package metadata (checked 2026-12-15) and must be re-checked against the exact build you use or ship. See [docs/LICENSING.md](docs/LICENSING.md) for the compatibility analysis.

| Component | License | Upstream |
| --- | --- | --- |
| darktable | GPL-3.0-or-later | https://www.darktable.org/ |
| RawTherapee | GPL-3.0-or-later, AGPL-3.0-or-later, MIT, IJG, BSL-1.0, Apache-2.0 (parts) | https://rawtherapee.com/ |
| OpenImageIO | BSD-3-Clause, MIT | https://openimageio.org/ |
| OpenColorIO | BSD-3-Clause | https://opencolorio.org/ |
| FFmpeg / ffprobe | LGPL-2.1-or-later or GPL-2.0-or-later and GPL-3.0-or-later depending on the build; Fedora `ffmpeg-free` reports GPL-3.0-or-later | https://ffmpeg.org/legal.html |
| G'MIC | CeCILL-2.1 or CeCILL-C, and GPL-3.0-or-later | https://gmic.eu/ |
| GEGL | GPL-3.0-or-later (tools), LGPL-3.0-or-later (library) | https://www.gegl.org/ |
| libvips | LGPL-2.1-or-later | https://www.libvips.org/ |
| ImageMagick | ImageMagick License | https://imagemagick.org/ |
| GraphicsMagick | MIT | http://www.graphicsmagick.org/ |
| Hugin (`align_image_stack`) | GPL-2.0-or-later | https://hugin.sourceforge.io/ |
| Enblend / Enfuse | GPL-2.0-or-later | https://enblend.sourceforge.net/ |
| ExifTool | GPL-1.0-or-later or Artistic-1.0-Perl | https://exiftool.org/ |
| NumPy | BSD-3-Clause and others (see license file) | https://numpy.org/ |
| scikit-image | BSD-2-Clause, BSD-3-Clause | https://scikit-image.org/ |
| OpenCV | Apache-2.0 (BSD-3-Clause for older releases) | https://opencv.org/ |
| MCP Python SDK | MIT | https://github.com/modelcontextprotocol/python-sdk |

Copies of the upstream license files available on the development machine are in [licenses/](licenses/). They are included for reference, and each remains under its original terms and copyright. Texts for FFmpeg, GraphicsMagick, ExifTool, Enblend and the MCP SDK are not copied here. Take them from the upstream project or from the exact package you ship.

## Test images

The RAW files in `samples/raw/` come from [PIXLS.US Play Raw](https://discuss.pixls.us/tag/play_raw), where the uploaders released them under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Authors and original filenames are in [samples/raw/README.md](samples/raw/README.md). The files are not stored in Git. Fetch them and verify them with `SHA256SUMS`.

## Documentation

[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) is adapted from the [Contributor Covenant 2.1](https://www.contributor-covenant.org/version/2/1/code_of_conduct/), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## If you redistribute

Before shipping binaries or a container image, include each component's license text and copyright notices, and provide the corresponding source (or a written offer) for GPL, LGPL and AGPL components at the shipped versions. Record the FFmpeg configure flags. This is a practical summary, not legal advice.
