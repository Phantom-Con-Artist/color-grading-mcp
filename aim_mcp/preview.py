"""Full-resolution scopes and display-referred preview comparisons."""

import math

import cv2
import numpy as np
from skimage import __version__ as skimage_version
from skimage.color import deltaE_ciede2000, rgb2lab

from .color import LUMA, srgb_transfer
from .images import engine_versions, render_linear

SCOPE_SPACE = "sRGB (D65)"
SCOPE_STAGE = "after display transfer, before clamp, resize and JPEG encoding"
PERCENTILES = (1, 10, 50, 90, 99)


def measure(linear, display):
    # The display transfer is monotonic with nominal endpoints 0 and 1.
    # Test the equivalent linear endpoints to avoid transfer approximation at white.
    high = np.any(linear >= 1, axis=-1)
    low = np.any(linear <= 0, axis=-1)
    luma = display @ LUMA
    bins = np.linspace(0, 1, 65)
    counts, _ = np.histogram(np.clip(luma, 0, 1), bins=bins)
    context = {"color_space": SCOPE_SPACE, "stage": SCOPE_STAGE}
    return {
        "dimensions": {"width": display.shape[1], "height": display.shape[0]},
        "histogram": {
            **context, "signal": "Rec.709-weighted sRGB luma Y prime",
            "range_handling": "values outside [0,1] accumulate in the end bins",
            "bin_edges": bins.tolist(), "counts": counts.tolist(),
        },
        "percentiles": {
            **context, "signal": "Rec.709-weighted sRGB luma Y prime",
            "values": dict(zip(map(str, PERCENTILES), np.percentile(luma, PERCENTILES).tolist())),
        },
        "clipping_percent": {
            **context, "criterion": "any RGB channel at or beyond its nominal endpoint",
            "highlight": 100 * float(high.mean()), "shadow": 100 * float(low.mean()),
        },
    }


def preview(recipe, max_size, regions=None):
    linear = render_linear(recipe)
    display = srgb_transfer(linear, encode=True)
    measurements = measure(linear, display)
    del linear
    height, width = display.shape[:2]
    patches = {}
    for name, region in (regions or {}).items():
        y0, y1 = math.floor(region.y * height), math.ceil((region.y + region.height) * height)
        x0, x1 = math.floor(region.x * width), math.ceil((region.x + region.width) * width)
        patches[name] = np.clip(display[y0:y1, x0:x1], 0, 1)
    np.clip(display, 0, 1, out=display)
    scale = min(1, max_size / max(width, height))
    thumbnail = cv2.resize(
        display, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA
    ) if scale < 1 else display
    return thumbnail, {
        "revision_id": recipe["revision_id"],
        "display_transform": recipe["display_transform"],
        "engine_versions": engine_versions(recipe["engine"]["backend"]),
        "preview_dimensions": {"width": thumbnail.shape[1], "height": thumbnail.shape[0]},
        "measurements": measurements,
    }, patches


def compare(left, right, max_size, regions):
    if left["source"]["sha256"] != right["source"]["sha256"]:
        raise ValueError("Comparison requires revisions of the same source content")
    if left["display_transform"] != right["display_transform"]:
        raise ValueError("Comparison requires a shared display transform")
    a, report_a, patches_a = preview(left, max_size, regions)
    b, report_b, patches_b = preview(right, max_size, regions)
    if a.shape != b.shape or report_a["measurements"]["dimensions"] != report_b["measurements"]["dimensions"]:
        raise ValueError("Comparison requires matching rendered image dimensions")
    ma, mb = report_a["measurements"], report_b["measurements"]
    region_reports = {}
    for name, region in (regions or {}).items():
        first, second = patches_a[name], patches_b[name]
        distances = []
        for start in range(0, len(first), 128):
            rows = slice(start, start + 128)
            distances.append(deltaE_ciede2000(rgb2lab(first[rows]), rgb2lab(second[rows])).ravel())
        delta = np.concatenate(distances)
        region_reports[name] = {
            "region": region.model_dump(), "metric": "CIEDE2000 per corresponding pixel",
            "color_space": "CIELAB (D65, 2 degree observer)",
            "stage": "after sRGB display transfer and clamp, before resize and JPEG encoding",
            "mean": float(delta.mean()), "p95": float(np.percentile(delta, 95)),
            "pixel_count": delta.size, "scikit_image_version": skimage_version,
        }
    return np.concatenate([a, b], axis=1), {
        "left": report_a, "right": report_b,
        "deltas_right_minus_left": {
            "clipping_percentage_points": {
                "color_space": SCOPE_SPACE, "stage": SCOPE_STAGE,
                "values": {key: mb["clipping_percent"][key] - ma["clipping_percent"][key]
                           for key in ("highlight", "shadow")},
            },
            "percentiles": {
                "color_space": SCOPE_SPACE, "stage": SCOPE_STAGE,
                "signal": mb["percentiles"]["signal"],
                "values": {key: value - ma["percentiles"]["values"][key]
                           for key, value in mb["percentiles"]["values"].items()},
            },
        },
        "regions": region_reports,
    }
