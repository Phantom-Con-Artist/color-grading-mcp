"""Full-resolution scopes and display-referred preview comparisons."""

import cv2
import numpy as np

from .color import LUMA, srgb_transfer
from .images import engine_versions, render_linear
from .measure import (
    HISTOGRAM_RANGE, RGB_EDGES, SCOPE_SPACE, SCOPE_STAGE, gamut, percentiles,
    region_color, region_delta, region_patch, rgb_scopes, vectorscope,
)


def measure(linear, display, output_profile="sRGB"):
    # The display transfer is monotonic with nominal endpoints 0 and 1.
    # Test the equivalent linear endpoints to avoid transfer approximation at white.
    high = np.any(linear >= 1, axis=-1)
    low = np.any(linear <= 0, axis=-1)
    luma = display @ LUMA
    counts, _ = np.histogram(np.clip(luma, 0, 1), bins=RGB_EDGES)
    luma_percentiles = percentiles(luma)
    del luma
    context = {"color_space": SCOPE_SPACE, "stage": SCOPE_STAGE}
    return {
        "dimensions": {"width": display.shape[1], "height": display.shape[0]},
        "histogram": {
            **context, "signal": "Rec.709-weighted sRGB luma Y prime",
            "range_handling": HISTOGRAM_RANGE,
            "bin_edges": RGB_EDGES.tolist(), "counts": counts.tolist(),
        },
        "percentiles": {
            **context, "signal": "Rec.709-weighted sRGB luma Y prime",
            "values": luma_percentiles,
        },
        "clipping_percent": {
            **context, "criterion": "any RGB channel at or beyond its nominal endpoint",
            "highlight": 100 * float(high.mean()), "shadow": 100 * float(low.mean()),
        },
        **rgb_scopes(linear, display),
        "vectorscope": vectorscope(display),
        "out_of_gamut": gamut(linear, output_profile),
    }


def preview(recipe, max_size, regions=None):
    linear = render_linear(recipe)
    display = srgb_transfer(linear, encode=True)
    measurements = measure(linear, display, recipe["output_profile"])
    del linear
    height, width = display.shape[:2]
    patches = {name: region_patch(display, region) for name, region in (regions or {}).items()}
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


def validate_comparison(left, right):
    if left["source"]["sha256"] != right["source"]["sha256"]:
        raise ValueError("Comparison requires revisions of the same source content")
    if left["display_transform"] != right["display_transform"]:
        raise ValueError("Comparison requires a shared display transform")


def measure_region(recipe, region, comparison=None):
    if comparison is not None:
        validate_comparison(recipe, comparison)
    display = srgb_transfer(render_linear(recipe), encode=True)
    dimensions = display.shape
    patch = region_patch(display, region)
    del display
    report = {
        "revision_id": recipe["revision_id"], "region": region.model_dump(),
        "display_transform": recipe["display_transform"],
        "engine_versions": engine_versions(recipe["engine"]["backend"]),
        **region_color(patch),
    }
    if comparison is not None:
        display = srgb_transfer(render_linear(comparison), encode=True)
        if display.shape != dimensions:
            raise ValueError("Comparison requires matching rendered image dimensions")
        second = region_patch(display, region)
        del display
        report["delta_e2000"] = {
            **region_delta(patch, second, region),
            "comparison_revision_id": comparison["revision_id"],
            "comparison_engine_versions": engine_versions(comparison["engine"]["backend"]),
        }
    return report


def compare(left, right, max_size, regions):
    validate_comparison(left, right)
    a, report_a, patches_a = preview(left, max_size, regions)
    b, report_b, patches_b = preview(right, max_size, regions)
    if a.shape != b.shape or report_a["measurements"]["dimensions"] != report_b["measurements"]["dimensions"]:
        raise ValueError("Comparison requires matching rendered image dimensions")
    ma, mb = report_a["measurements"], report_b["measurements"]
    region_reports = {
        name: region_delta(patches_a[name], patches_b[name], region)
        for name, region in (regions or {}).items()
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
