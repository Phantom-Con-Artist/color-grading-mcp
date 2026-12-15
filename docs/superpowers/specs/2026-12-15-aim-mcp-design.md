# AIM v1 MCP design

## Intent and goals

AIM lets a local agent iterate on a photo grade from a brief. It inspects the source, proposes editable candidates, returns previews and measurements, compares revisions, and exports a selected result with its rendering provenance. Source photos are read-only. An earlier revision can be rendered, exported, or used as the parent of a new revision.

The v1 scope covers camera RAW, JPEG, and TIFF. Local masks, video, remote transport, and existing darktable edit import are outside v1.

## Interface and storage

AIM uses typed FastMCP tools over stdio and exposes the selected backend's controls and ranges through `inspect_image`. The interface is `inspect_image`, `create_grade`, `update_grade`, `render_preview`, `compare_grades`, `measure_region`, and `export_image`.

Each `grades/<image-stem>/rev-N.json` is immutable and records the schema version, parent revision, source path and SHA-256, detected and assumed input color space, backend and versions, working space, display transform, output profile, and parameters. The server verifies the source digest at render time. Revision numbers are allocated under a per-image lock.

Schema version 2 stores `params` as `{"correct": {...}, "grade": {...}}`. The server migrates version 1 flat recipes in memory on load, assigning the new controls their identity values and retaining the original render arithmetic. A child of a version 1 revision is saved in version 2 and the original file stays intact. Both `create_grade` and `update_grade` accept flat controls or a `correct` and/or `grade` object under `params`. Mixing forms in one call is an error. Updates merge supplied fields, including fields within a wheel or hue band, and replace `tone_curve` as a complete array. Unknown keys, nonnumeric values for numeric controls, nonfinite numbers, and out-of-range values are errors. `inspect_image` exposes the model-generated flat `params` and `staged_params` schemas and an `order` list with stage-qualified names.

## Grading controls

After color-managed development, both RAW and raster use the same NumPy pipeline on linear Rec.709 RGB in chunks of up to 128 rows. The correction stage applies `exposure`, `temperature`, `tint`, `black_point`, and `white_point`. Exposure and white-balance gains are computed together, then black and white points are applied together. The creative stage applies `contrast`, `tone_curve`, `three_way`, `hsl`, and `saturation` in that order. Omitted fields have identity defaults. Linear luminance `Y` uses Rec.709 weights `(0.2126, 0.7152, 0.0722)`.

### Correct

- `exposure` ranges from −5 to +5 stops. `temperature` and `tint` each range from −100 to +100, with positive values warming the image and adding magenta, respectively. All three default to 0. With `t = temperature / 100` and `i = tint / 100`, the RGB white-balance gains are `2**(0.5*t + 0.25*i)`, `2**(-0.25*i)`, and `2**(-0.5*t + 0.25*i)`. Divide that gain vector by its Rec.709-weighted luminance, then multiply by `2**exposure` and apply to the channels.
- `black_point` and `white_point` are output levels in linear Rec.709 RGB. Each is in [0, 1], with defaults 0 and 1 and `white_point > black_point`. Each channel follows `out = black_point + (white_point - black_point) * in`, mapping input 0 to the black point and input 1 to the white point. Values outside the nominal input interval extend along the same line.

### Contrast and tone curve

`contrast` ranges from 0.25 to 4 and defaults to 1. A power law scales log distance from the scene-linear mid-gray pivot `p = 0.18`. For nonzero `Y`, the result is `sign(Y) * p * (abs(Y) / p)**contrast`. Zero stays zero. This signed extension and the positive branch share the same exponent. Contrast above 1 darkens positive luminance below the pivot and brightens it above the pivot.

`tone_curve` maps the resulting luminance through 2 to 16 linearly interpolated points in [0, 1], with strictly increasing x and nondecreasing y. The first x is 0 and the last x is 1. Outside that domain the curve extends with slope 1 from either endpoint. The default points are (0, 0) and (1, 1). The two operations replace RGB luminance while preserving the original channel differences from luminance.

### Three-way wheels

`three_way` contains `shadows`, `midtones`, `highlights`, and `global_wheel`. Each wheel has `hue` in [0, 360] degrees (0 and 360 both red), `chroma` in [0, 1], and `lift` in [−1, 1], all defaulting to 0. Let `v` be HSV-to-RGB at that hue with saturation and value both 1, interpreted as a linear RGB direction. Each wheel adds the vector `0.1 * chroma * (v - Y(v)) + lift`, where scalar luminance and lift apply equally to all three channels. The chroma term has zero Rec.709 luminance. The global wheel always has weight 1.

The other weights depend on luminance after contrast and the tone curve, before any wheel. `balance` is in [−1, 1] and defaults to 0. `blend` is in [0, 1] and defaults to 0.5. Define `S(t) = u² * (3 - 2*u)` with `u = clamp(t, 0, 1)`. The crossover centers are `c1 = 0.25 + 0.125*balance` and `c2 = 0.75 + 0.125*balance`, with half-width `w = 0.05 + 0.20*blend`. For each center, `Ti = S((Y - (ci - w)) / (2*w))`. The shadow, midtone, and highlight weights are `1 - T1`, `T1 - T2`, and `T2`. They vary smoothly, are nonnegative, and sum to 1. Positive balance moves both crossovers toward brighter values. Higher blend widens both transitions.

### Per-hue HSL and global saturation

`hsl` calculates hue in OKLCh using the D65 linear sRGB matrices for the Rec.709 primaries. The conversion takes signed cube roots in LMS and cubes them on the inverse. The band centers in cyclic order are red 29°, orange 55°, yellow 105°, green 145°, aqua 195°, blue 264°, purple 300°, and magenta 330°. [Oklab conversion matrices](https://bottosson.github.io/posts/oklab/#converting-from-linear-srgb-to-oklab)

For each band, take the signed shortest angular distance `d` from its center to the original pixel hue. Let `w` be the angular gap to the previous center for negative `d`, or the gap to the next center otherwise, wrapping through 360°. The hue weight is `S(1 - abs(d) / w)`. Adjacent bands overlap smoothly and their hue weights sum to 1. Multiply each weight by `S((C - 0.000001) / (0.01 - 0.000001))` using original OKLCh chroma `C` to fade the adjustments out near neutral.

Each band has `hue_shift` in [−180, 180] degrees (default 0), `saturation` in [0, 2] (default 1), and `luminance` in [−1, 1] (default 0). Sum the weighted hue shifts and add them to the original hue. Multiply original chroma by `1 + sum(weight * (saturation - 1))`. Add `sum(weight * luminance)` to OKLab lightness `L`. Convert the adjusted color back to linear RGB. The pipeline leaves excursions available to the gamut measurements.

The last control, `grade.saturation`, multiplies the final RGB differences from linear Rec.709 luminance by a factor in [0, 2] with default 1.

## Rendering and measurement

The Rome experiment supplies the RAW development and luminance/chroma grading seed. RawTherapee demosaics and develops RAW files with a generated PP3 and a 16-bit wide-gamut TIFF intermediate. RAW uses the camera white balance and RawTherapee's automatic camera profile. JPEG and TIFF use embedded ICC first, then supported EXIF declarations, then an explicit sRGB assumption. ICC conversion uses LittleCMS. Both correction and creative grading act on the developed image, so they cannot recover information clipped during RAW development.

Previews share an OCIO sRGB display transform. Luma percentiles and RGB channel means and percentiles (1, 10, 50, 90, 99) use full-resolution display values before clamp and resize. The luma histogram and RGB parade each use 64 bins per signal and fold out-of-range values into their end bins. Highlight and shadow clipping count values at or beyond the respective endpoints, both per channel and by any-channel hit. The full-resolution vectorscope uses display-clamped CIELAB D65 with the 2° observer. It uses 32 bins per axis over [−128, 128], with counts indexed by ascending b* row then ascending a* column. Plot +a* right and +b* up, with the lowest b* row at the bottom.

The gamut report counts values strictly outside [0, 1] after the grade and before display conversion or clamping. Linear Rec.709 includes per-channel and any-channel percentages. The recipe's selected output gamut includes the any-channel percentage. sRGB shares the working primaries. Adobe RGB (1998) uses an unbounded relative-colorimetric transform to the installed ICC profile with its tone curves replaced by identity curves. The strict endpoints include numerical excursions from the rendering pipeline and ICC matrix.

Regional tools sample full-resolution, display-clamped pixels. Normalized rectangle starts round down and ends round up to pixel boundaries. `measure_region` averages per-pixel Lab and derives LCh from that mean. Neutral drift is the mean point's distance from the neutral axis, √(a*² + b*²). Lab hue is undefined at C* ≤ 0.01. The skin-tone deviation uses the shortest unsigned angular difference between the region's mean U/V vector and the conventional −I skin reference at 123°, counterclockwise from +U toward +V. The report uses BT.601 coefficients on sRGB R′G′B′ values with U = 0.492(B′ − Y′) and V = 0.877(R′ − Y′). Hue and deviation are undefined at mean U/V magnitude ≤ 10⁻⁶.

Comparisons require the same source content, display transform, and rendered dimensions. `compare_grades` returns both complete scope reports and right-minus-left clipping and luma percentile differences. Its named rectangles and `measure_region`'s optional second revision report mean and P95 CIEDE2000 over corresponding pixels in Lab D65.

Exports use an embedded sRGB or Adobe RGB (1998) ICC profile in an 8-bit JPEG or a 16-bit TIFF. Each export has a JSON sidecar with the full recipe, the chosen ICC profile digest, and the versions used for the render. The transport, recipe storage, still-image adapters, color operations, and comparison code have separate modules so later mask and video work can reuse the applicable pieces.
