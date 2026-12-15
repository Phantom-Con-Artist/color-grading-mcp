"""Measurement conventions for full-resolution grades and selected regions."""

import hashlib
import math

import numpy as np
from skimage import __version__ as skimage_version
from skimage.color import deltaE_ciede2000, rgb2lab

from .color import PROFILES, WORKING_SPACE, icc_transform

CHANNELS = ("R", "G", "B")
PERCENTILES = (1, 10, 50, 90, 99)
RGB_EDGES = np.linspace(0, 1, 65)
SCOPE_SPACE = "sRGB (D65)"
SCOPE_STAGE = "after display transfer, before clamp, resize and JPEG encoding"
HISTOGRAM_RANGE = "values outside [0,1] accumulate in the end bins"
LAB_SPACE = "CIELAB (D65, 2 degree observer)"
LAB_STAGE = "after sRGB display transfer and clamp, before resize and JPEG encoding"
GAMUT_STAGE = "after grading in linear light, before display transfer and clamping"
SKIN_REFERENCE_DEGREES = 123.0


def percentiles(samples):
    return dict(zip(map(str, PERCENTILES), np.percentile(samples, PERCENTILES).tolist()))


def rgb_scopes(linear, display):
    stats, parade = {}, {}
    context = {"color_space": SCOPE_SPACE, "stage": SCOPE_STAGE}
    for index, channel in enumerate(CHANNELS):
        values = display[..., index]
        endpoints = linear[..., index]
        stats[channel] = {
            "mean": float(values.mean(dtype=np.float64)),
            "percentiles": percentiles(values),
            "clipping_percent": {
                "highlight": 100 * float((endpoints >= 1).mean()),
                "shadow": 100 * float((endpoints <= 0).mean()),
            },
        }
        counts, _ = np.histogram(np.clip(values, 0, 1), bins=RGB_EDGES)
        parade[channel] = counts.tolist()
    return {
        "channel_statistics": {
            **context, "clipping_criterion": "channel at or beyond its nominal endpoint",
            "channels": stats,
        },
        "rgb_parade": {
            **context, "range_handling": HISTOGRAM_RANGE,
            "bin_edges": RGB_EDGES.tolist(), "counts": parade,
        },
    }


def vectorscope(display):
    bins = 32
    edges = np.linspace(-128, 128, bins + 1)
    bin_width = edges[1] - edges[0]
    counts = np.zeros((bins, bins), dtype=np.int64)
    for start in range(0, len(display), 128):
        lab = rgb2lab(np.clip(display[start:start + 128], 0, 1))
        # Clip indices so the final edge is included.
        ab = np.floor((lab[..., 1:] - edges[0]) / bin_width).astype(np.intp)
        np.clip(ab, 0, bins - 1, out=ab)
        indices = ab[..., 1] * bins + ab[..., 0]
        counts += np.bincount(indices.ravel(), minlength=counts.size).reshape(counts.shape)
    return {
        "color_space": LAB_SPACE, "stage": LAB_STAGE,
        "orientation": "counts[b* bin][a* bin] in ascending order. Plot +a* right and +b* up.",
        "bin_edges": edges.tolist(), "counts": counts.tolist(),
        "scikit_image_version": skimage_version,
    }


def gamut(linear, output_profile):
    channel_counts = np.zeros(3, dtype=np.int64)
    working_any_count = output_any_count = 0
    # The working primaries and the sRGB target share the same gamut.
    profile = PROFILES[output_profile].read_bytes() if output_profile != "sRGB" else None
    for start in range(0, len(linear), 128):
        rows = linear[start:start + 128]
        outside = (rows < 0) | (rows > 1)
        channel_counts += np.count_nonzero(outside, axis=(0, 1))
        working_any_count += np.count_nonzero(np.any(outside, axis=-1))
        if profile is not None:
            target = icc_transform(rows, profile, encode=True, linear_output=True)
            output_any_count += np.count_nonzero(np.any((target < 0) | (target > 1), axis=-1))
    pixels = linear.shape[0] * linear.shape[1]
    working_percent = 100 * (working_any_count / pixels)
    output_percent = working_percent if profile is None else 100 * (output_any_count / pixels)
    output = {
        "profile": output_profile, "color_space": f"Linear {output_profile}",
        "stage": f"{GAMUT_STAGE}, expressed in the selected output primaries",
        "any_channel_percent": output_percent,
    }
    if profile is not None:
        output["icc_sha256"] = hashlib.sha256(profile).hexdigest()
    return {
        "criterion": "any tested value strictly below 0 or above 1",
        "working_space": {
            "color_space": WORKING_SPACE, "stage": GAMUT_STAGE,
            "per_channel_percent": dict(zip(CHANNELS, (100 * (channel_counts / pixels)).tolist())),
            "any_channel_percent": working_percent,
        },
        "output_profile": output,
    }


def region_patch(display, region):
    height, width = display.shape[:2]
    y0 = min(math.floor(region.y * height), height - 1)
    x0 = min(math.floor(region.x * width), width - 1)
    y1 = max(y0 + 1, math.ceil((region.y + region.height) * height))
    x1 = max(x0 + 1, math.ceil((region.x + region.width) * width))
    return np.clip(display[y0:y1, x0:x1], 0, 1)


def region_color(patch):
    pixel_count = patch.shape[0] * patch.shape[1]
    lab_sum = np.zeros(3, dtype=np.float64)
    for start in range(0, len(patch), 128):
        lab_sum += rgb2lab(patch[start:start + 128]).sum(axis=(0, 1), dtype=np.float64)
    lightness, a, b = (lab_sum / pixel_count).tolist()
    chroma = math.hypot(a, b)
    # YUV is linear in R'G'B', so converting the mean yields the mean chroma vector.
    red, green, blue = patch.mean(axis=(0, 1), dtype=np.float64).tolist()
    y = 0.299 * red + 0.587 * green + 0.114 * blue
    u, v = 0.492 * (blue - y), 0.877 * (red - y)
    hue = math.degrees(math.atan2(v, u)) % 360 if math.hypot(u, v) > 1e-6 else None
    return {
        "pixel_count": pixel_count,
        "lab": {
            "color_space": LAB_SPACE, "stage": LAB_STAGE,
            "mean": {"L*": lightness, "a*": a, "b*": b},
            "lch": {
                "L*": lightness, "C*": chroma,
                "hue_degrees": math.degrees(math.atan2(b, a)) % 360 if chroma > 0.01 else None,
            },
            "neutral_drift": chroma,
            "neutral_drift_metric": "C* of mean Lab, the distance from the neutral axis",
            "scikit_image_version": skimage_version,
        },
        "skin_tone_line": {
            "color_space": "BT.601 coefficients, analog Y'UV from sRGB R'G'B'", "stage": LAB_STAGE,
            "reference": "Conventional vectorscope skin-tone reference (-I line)",
            "orientation": "+U right, +V up, counterclockwise from +U",
            "metric": "shortest unsigned angle from the mean U/V vector to the reference",
            "reference_degrees": SKIN_REFERENCE_DEGREES,
            "mean_hue_degrees": hue,
            "deviation_degrees": abs((hue - SKIN_REFERENCE_DEGREES + 180) % 360 - 180)
            if hue is not None else None,
        },
    }


def region_delta(first, second, region):
    distances = []
    for start in range(0, len(first), 128):
        rows = slice(start, start + 128)
        distances.append(deltaE_ciede2000(rgb2lab(first[rows]), rgb2lab(second[rows])).ravel())
    delta = np.concatenate(distances)
    return {
        "region": region.model_dump(), "metric": "CIEDE2000 per corresponding pixel",
        "color_space": LAB_SPACE, "stage": LAB_STAGE,
        "mean": float(delta.mean()), "p95": float(np.percentile(delta, 95)),
        "pixel_count": delta.size, "scikit_image_version": skimage_version,
    }
