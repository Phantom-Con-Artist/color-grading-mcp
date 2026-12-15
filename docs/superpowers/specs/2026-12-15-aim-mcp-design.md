# AIM v1 MCP design

## Intent and goals

AIM lets a local agent iterate on a photo grade from a brief. It inspects the source, proposes editable candidates, returns previews and measurements, compares revisions, and exports a selected result with its rendering provenance. Source photos are read-only. An earlier revision can be rendered, exported, or used as the parent of a new revision.

The v1 scope covers camera RAW, JPEG, and TIFF. Local masks, video, remote transport, and existing darktable edit import are outside v1.

## Interface and storage

A thin CLI passthrough would expose more engine switches immediately, but would leave validation, provenance, and comparison semantics to each client. AIM uses typed FastMCP tools over stdio and exposes the selected backend's controls and ranges through `inspect_image`. The interface is `inspect_image`, `create_grade`, `update_grade`, `render_preview`, `compare_grades`, and `export_image`.

Each `grades/<image-stem>/rev-N.json` is immutable and records the schema version, parent revision, source path and SHA-256, detected and assumed input color space, backend and versions, working space, display transform, output profile, and parameters. The server verifies the source digest at render time. Revision numbers are allocated under a per-image lock.

## Rendering and measurement

The Rome experiment supplies the RAW development and luminance/chroma grading seed. RAW files develop through RawTherapee with a generated PP3 and a 16-bit wide-gamut TIFF intermediate. RAW uses the camera white balance and RawTherapee's automatic camera profile. JPEG and TIFF use embedded ICC first, then supported EXIF declarations, then an explicit sRGB assumption. ICC conversion uses LittleCMS. NumPy applies exposure in stops, relative temperature and tint, a piecewise linear luminance curve, and saturation in linear Rec.709 RGB. Grade adjustments act on the developed image, so they cannot recover information clipped during RAW development.

Previews share an OCIO sRGB display transform. Scopes use full-resolution display-referred values before clamp and resize. The histogram folds out-of-range values into its end bins. Clipping counts pixels with any channel reaching a nominal endpoint. Comparisons require the same source content and show right-minus-left scope differences. Optional normalized rectangles report per-pixel CIEDE2000 in Lab D65 after the display clamp.

Exports use an embedded sRGB or Adobe RGB (1998) ICC profile in an 8-bit JPEG or a 16-bit TIFF. Each export has a JSON sidecar with the full recipe, the chosen ICC profile digest, and the versions used for the render. The transport, recipe storage, still-image adapters, color operations, and comparison code have separate modules so later mask and video work can reuse the applicable pieces.
