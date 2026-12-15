# Licensing and third-party tools

The server code in this repository is licensed under the **GNU Affero General Public License v3.0 or later** ([LICENSE](../LICENSE)).

## Compatibility check

License data below comes from the Fedora packages installed on the development machine (`rpm -q --qf '%{LICENSE}'`, checked 2026-12-15). Re-check it for every build you actually ship.

| Tool | Package license | With AGPL-3.0-or-later |
| --- | --- | --- |
| darktable | GPL-3.0-or-later | Compatible |
| RawTherapee | GPL-3.0-or-later, AGPL-3.0-or-later, plus MIT, IJG, BSL-1.0, Apache-2.0 parts | Compatible |
| GEGL | GPL-3.0-or-later, LGPL-3.0-or-later | Compatible |
| G'MIC | CeCILL-2.1 or CeCILL-C, GPL-3.0-or-later | Compatible (CeCILL v2.1 names the GPL and AGPL as compatible) |
| FFmpeg (Fedora `ffmpeg-free`) | GPL-3.0-or-later | Compatible. Other builds vary: an LGPL-only build is also fine, but a GPLv2-only build is not. |
| Hugin, Enblend/Enfuse | GPL-2.0-or-later | Compatible, because the "or later" option allows GPLv3 terms |
| libvips | LGPL-2.1-or-later | Compatible |
| OpenImageIO, OpenColorIO | BSD-3-Clause (and MIT) | Compatible |
| ImageMagick | ImageMagick License | Compatible with GPLv3 |
| GraphicsMagick | MIT | Compatible |
| ExifTool | GPL-1.0-or-later or Artistic-1.0-Perl | Compatible |
| NumPy, scikit-image, OpenCV | BSD, MIT, Apache-2.0 | Compatible (Apache-2.0 is GPLv3-compatible, not GPLv2-compatible) |
| MCP Python SDK | MIT | Compatible |

**Result:** no conflicts found. Nothing is GPL-2.0-only, which is the case that would block AGPLv3. The permissive licenses (BSD, MIT, Apache-2.0) allow use inside an AGPL project.

## How the tools are used

The server starts these tools as separate programs, or imports their Python bindings. Shipping them next to the server is an *aggregate* of separate programs, so each keeps its own license and the AGPL does not relicense it. Importing a GPL library such as the Python bindings makes the combined program a work that must be GPL-compatible. AGPL-3.0-or-later meets that for every library listed above.

## If you bundle binaries

1. Ship each tool's license text and copyright notices.
2. Provide the corresponding source, or a written offer for it, for every GPL, LGPL and AGPL component, for the exact versions shipped.
3. Record the exact FFmpeg build flags. `--enable-gpl`, `--enable-version3` and `--enable-nonfree` change the license, and a `--enable-nonfree` build cannot be redistributed.
4. Keep notices current in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## AGPL section 13 (network use)

If you run a modified version of this server as a network service, users who interact with it must be able to get its source. A local stdio server used only by its own operator is not affected.

This is a practical summary, not legal advice.
