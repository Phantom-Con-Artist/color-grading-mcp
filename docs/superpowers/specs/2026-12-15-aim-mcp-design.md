# AIM v1 MCP design

## Intent and goals

AIM lets a local agent iterate on a photo grade from a brief. It inspects the source, proposes editable candidates, returns previews and measurements, compares revisions, and exports a selected result with its rendering provenance. Source photos are read-only. An earlier revision can be rendered, exported, or used as the parent of a new revision.

The v1 scope covers camera RAW, JPEG, and TIFF. Local masks, video, remote transport, and existing darktable edit import are outside v1.

## Interface and storage

AIM uses typed FastMCP tools over stdio and exposes the selected backend's controls and ranges through `inspect_image`. The interface is `inspect_image`, `create_grade`, `update_grade`, `render_preview`, `compare_grades`, `measure_region`, and `export_image`.

Each `grades/<image-stem>/rev-N.json` is immutable and records the schema version, parent revision, source path and SHA-256, detected and assumed input color space, backend and versions, working space, display transform, output profile, and parameters. The server verifies the source digest at render time. Revision numbers are allocated under a per-image lock.

## Rendering and measurement

The Rome experiment supplies the RAW development and luminance/chroma grading seed. RAW files develop through RawTherapee with a generated PP3 and a 16-bit wide-gamut TIFF intermediate. RAW uses the camera white balance and RawTherapee's automatic camera profile. JPEG and TIFF use embedded ICC first, then supported EXIF declarations, then an explicit sRGB assumption. ICC conversion uses LittleCMS. NumPy applies exposure in stops, relative temperature and tint, a piecewise linear luminance curve, and saturation in linear Rec.709 RGB. Grade adjustments act on the developed image, so they cannot recover information clipped during RAW development.

Previews share an OCIO sRGB display transform. Luma percentiles and RGB channel means and percentiles (1, 10, 50, 90, 99) use full-resolution display values before clamp and resize. The luma histogram and RGB parade each use 64 bins per signal and fold out-of-range values into their end bins. Highlight and shadow clipping count values at or beyond the respective endpoints, both per channel and by any-channel hit. The full-resolution vectorscope uses display-clamped CIELAB D65 with the 2° observer. It uses 32 bins per axis over [−128, 128], with counts indexed by ascending b* row then ascending a* column. Plot +a* right and +b* up, with the lowest b* row at the bottom.

The gamut report counts values strictly outside [0, 1] after the grade and before display conversion or clamping. Linear Rec.709 includes per-channel and any-channel percentages. The recipe's selected output gamut includes the any-channel percentage. sRGB shares the working primaries. Adobe RGB (1998) uses an unbounded relative-colorimetric transform to the installed ICC profile with its tone curves replaced by identity curves. The strict endpoints include numerical excursions from the rendering pipeline and ICC matrix.

Regional tools sample full-resolution, display-clamped pixels. Normalized rectangle starts round down and ends round up to pixel boundaries. `measure_region` averages per-pixel Lab and derives LCh from that mean. Neutral drift is the mean point's distance from the neutral axis, √(a*² + b*²). Lab hue is undefined at C* ≤ 0.01. The skin-tone deviation uses the shortest unsigned angular difference between the region's mean U/V vector and the conventional −I skin reference at 123°, counterclockwise from +U toward +V. The report uses BT.601 coefficients on sRGB R′G′B′ values with U = 0.492(B′ − Y′) and V = 0.877(R′ − Y′). Hue and deviation are undefined at mean U/V magnitude ≤ 10⁻⁶.

Comparisons require the same source content, display transform, and rendered dimensions. `compare_grades` returns both complete scope reports and right-minus-left clipping and luma percentile differences. Its named rectangles and `measure_region`'s optional second revision report mean and P95 CIEDE2000 over corresponding pixels in Lab D65.

Exports use an embedded sRGB or Adobe RGB (1998) ICC profile in an 8-bit JPEG or a 16-bit TIFF. Each export has a JSON sidecar with the full recipe, the chosen ICC profile digest, and the versions used for the render. The transport, recipe storage, still-image adapters, color operations, and comparison code have separate modules so later mask and video work can reuse the applicable pieces.
