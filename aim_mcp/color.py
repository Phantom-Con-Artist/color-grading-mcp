"""ICC interpretation, OCIO transfer, and the shared floating-point grade."""

from colorsys import hsv_to_rgb
import ctypes as ct
from functools import cache
from pathlib import Path

import numpy as np
import PyOpenColorIO as ocio

from .controls import GradeParams

WORKING_SPACE = "Linear Rec.709 (sRGB)"
DISPLAY_TRANSFORM = "sRGB transfer (D65), AIM v1"
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
GRADE_ORDER = [
    "correct.exposure", "correct.temperature", "correct.tint", "correct.black_point", "correct.white_point",
    "grade.contrast", "grade.tone_curve", "grade.three_way", "grade.hsl", "grade.saturation",
]
CONTRAST_PIVOT = 0.18
HUE_BANDS = (
    ("red", 29), ("orange", 55), ("yellow", 105), ("green", 145),
    ("aqua", 195), ("blue", 264), ("purple", 300), ("magenta", 330),
)

# Björn Ottosson's D65 linear sRGB / Oklab matrices, updated January 2021.
RGB_TO_LMS = np.array([
    [0.4122214708, 0.5363325363, 0.0514459929],
    [0.2119034982, 0.6806995451, 0.1073969566],
    [0.0883024619, 0.2817188376, 0.6299787005],
], dtype=np.float32)
LMS_ROOT_TO_OKLAB = np.array([
    [0.2104542553, 0.7936177850, -0.0040720468],
    [1.9779984951, -2.4285922050, 0.4505937099],
    [0.0259040371, 0.7827717662, -0.8086757660],
], dtype=np.float32)
OKLAB_TO_LMS_ROOT = np.array([
    [1, 0.3963377774, 0.2158037573],
    [1, -0.1055613458, -0.0638541728],
    [1, -0.0894841775, -1.2914855480],
], dtype=np.float32)
LMS_TO_RGB = np.array([
    [4.0767416621, -3.3077115913, 0.2309699292],
    [-1.2684380046, 2.6097574011, -0.3413193965],
    [-0.0041960863, -0.7034186147, 1.7076147010],
], dtype=np.float32)
PROFILES = {
    "sRGB": Path("/usr/share/color/icc/colord/sRGB.icc"),
    "Adobe RGB (1998)": Path("/usr/share/color/icc/colord/AdobeRGB1998.icc"),
}


@cache
def srgb_processor(encode):
    transform = ocio.ExponentWithLinearTransform(
        gamma=[2.4, 2.4, 2.4, 1], offset=[0.055, 0.055, 0.055, 0],
        negativeStyle=ocio.NEGATIVE_LINEAR,
        direction=ocio.TRANSFORM_DIR_INVERSE if encode else ocio.TRANSFORM_DIR_FORWARD,
    )
    return ocio.Config().getProcessor(transform).getDefaultCPUProcessor()


def srgb_transfer(rgb, *, encode):
    rgb = np.array(rgb, dtype=np.float32, order="C", copy=True)
    srgb_processor(encode).applyRGB(rgb)
    return rgb


@cache
def lcms():
    library = ct.CDLL("liblcms2.so.2")
    ptr, uint = ct.c_void_p, ct.c_uint32
    signatures = {
        "cmsOpenProfileFromMem": (ptr, ptr, uint),
        "cmsBuildGamma": (ptr, ptr, ct.c_double),
        "cmsWriteTag": (ct.c_int, ptr, uint, ptr),
        "cmsFreeToneCurve": (None, ptr),
        "cmsCreateTransform": (ptr, ptr, uint, ptr, uint, uint, uint),
        "cmsDoTransform": (None, ptr, ptr, ptr, uint),
        "cmsDeleteTransform": (None, ptr),
        "cmsCloseProfile": (ct.c_int, ptr),
        "cmsGetEncodedCMMversion": (ct.c_int,),
    }
    for name, (result, *arguments) in signatures.items():
        function = getattr(library, name)
        function.restype = result
        function.argtypes = arguments
    return library


def linearize_profile(lib, profile):
    gamma = lib.cmsBuildGamma(None, 1)
    if not gamma:
        raise ValueError("Could not allocate a linear ICC tone curve")
    try:
        for channel in b"rgb":
            tag = int.from_bytes(bytes([channel]) + b"TRC", "big")
            if not lib.cmsWriteTag(profile, tag, gamma):
                raise ValueError("Could not set a linear ICC tone curve")
    finally:
        lib.cmsFreeToneCurve(gamma)


def icc_transform(pixels, profile, *, encode=False, linear_output=False):
    """Use relative colorimetric ICC conversion with floating-point RGB buffers.

    For an RGB matrix-profile export, linear_output bypasses the profile's
    encoding curves so gamut checks can see values beyond the endpoints.
    """
    lib = lcms()
    srgb = PROFILES["sRGB"].read_bytes()
    linear = lib.cmsOpenProfileFromMem(srgb, len(srgb))
    if not linear:
        raise ValueError("Could not open the system sRGB profile")
    other = transform = None
    try:
        linearize_profile(lib, linear)
        other = lib.cmsOpenProfileFromMem(profile, len(profile))
        if not other:
            raise ValueError("Could not open embedded or requested ICC profile")
        if linear_output:
            linearize_profile(lib, other)
        input_profile, output_profile = (linear, other) if encode else (other, linear)
        # LittleCMS pixel format fields: float, RGB (4) or Gray (3), channel count, 4 bytes.
        channels = pixels.shape[-1]
        pixel_format = (1 << 22) | ((3 if channels == 1 else 4) << 16) | (channels << 3) | 4
        rgb_float = (1 << 22) | (4 << 16) | (3 << 3) | 4
        # Keep the linear matrix path unbounded for gamut measurements.
        flags = 0x0100 if linear_output else 0  # cmsFLAGS_NOOPTIMIZE
        transform = lib.cmsCreateTransform(input_profile, pixel_format, output_profile, rgb_float, 1, flags)
        if not transform:
            raise ValueError("ICC profile is incompatible with the image channels")
        pixels = np.ascontiguousarray(pixels, dtype=np.float32)
        output = np.empty((*pixels.shape[:2], 3), dtype=np.float32)
        lib.cmsDoTransform(transform, pixels.ctypes.data, output.ctypes.data, output.size // 3)
        return output
    finally:
        if transform:
            lib.cmsDeleteTransform(transform)
        if other:
            lib.cmsCloseProfile(other)
        lib.cmsCloseProfile(linear)


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def wheel_offset(wheel):
    rgb = np.array(hsv_to_rgb(wheel.hue % 360 / 360, 1, 1), dtype=np.float32)
    return (rgb - rgb @ LUMA) * (0.1 * wheel.chroma) + wheel.lift


def apply_wheels(rgb, luma, offsets, balance, blend):
    shadows, midtones, highlights, global_offset = offsets
    half_width = 0.05 + 0.20 * blend
    shift = 0.125 * balance
    to_mid = smoothstep((luma - (0.25 + shift - half_width)) / (2 * half_width))
    to_high = smoothstep((luma - (0.75 + shift - half_width)) / (2 * half_width))
    rgb += global_offset
    rgb += (1 - to_mid)[..., None] * shadows
    rgb += (to_mid - to_high)[..., None] * midtones
    rgb += to_high[..., None] * highlights


def active_hue_bands(hsl):
    for index, (name, center) in enumerate(HUE_BANDS):
        band = getattr(hsl, name)
        if band.hue_shift or band.saturation != 1 or band.luminance:
            previous = HUE_BANDS[index - 1][1]
            following = HUE_BANDS[(index + 1) % len(HUE_BANDS)][1]
            yield band, center, (center - previous) % 360, (following - center) % 360


def apply_hsl(rgb, bands):
    lab = np.cbrt(rgb @ RGB_TO_LMS.T) @ LMS_ROOT_TO_OKLAB.T
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
    # Float32 matrix roundoff can give mathematically neutral RGB a tiny chroma.
    chroma_weight = smoothstep((chroma - 1e-6) / (0.01 - 1e-6))
    hue_shift = np.zeros_like(hue)
    chroma_delta = np.zeros_like(hue)
    lightness_shift = np.zeros_like(hue)
    for band, center, left_width, right_width in bands:
        distance = (hue - center + 180) % 360 - 180
        width = np.where(distance < 0, left_width, right_width).astype(hue.dtype)
        weight = smoothstep(1 - np.abs(distance) / width) * chroma_weight
        hue_shift += weight * band.hue_shift
        chroma_delta += weight * (band.saturation - 1)
        lightness_shift += weight * band.luminance

    changed = (hue_shift != 0) | (chroma_delta != 0) | (lightness_shift != 0)
    angle = np.radians(hue[changed] + hue_shift[changed])
    new_chroma = chroma[changed] * (1 + chroma_delta[changed])
    adjusted = np.stack((lab[..., 0][changed] + lightness_shift[changed],
                         new_chroma * np.cos(angle), new_chroma * np.sin(angle)), axis=-1)
    lms_root = adjusted @ OKLAB_TO_LMS_ROOT.T
    rgb[changed] = (lms_root ** 3) @ LMS_TO_RGB.T


def apply_grade(rgb, params: GradeParams):
    result = np.empty_like(rgb)
    warm, tint = params.temperature / 100, params.tint / 100
    gains = np.exp2(np.array([0.5 * warm + 0.25 * tint, -0.25 * tint,
                              -0.5 * warm + 0.25 * tint], dtype=np.float32))
    gains *= 2 ** params.exposure / (gains @ LUMA)
    x, y = zip(*[(point.x, point.y) for point in params.tone_curve])
    offsets = tuple(wheel_offset(wheel) for wheel in (
        params.three_way.shadows, params.three_way.midtones, params.three_way.highlights,
        params.three_way.global_wheel,
    ))
    use_wheels = any(offset.any() for offset in offsets)
    bands = tuple(active_hue_bands(params.hsl))
    for start in range(0, len(rgb), 128):
        rows = slice(start, start + 128)
        # Correct in linear Rec.709 before the creative operations.
        balanced = rgb[rows] * gains
        if params.black_point != 0 or params.white_point != 1:
            balanced *= params.white_point - params.black_point
            balanced += params.black_point
        luma = balanced @ LUMA
        contrasted = luma
        if params.contrast != 1:
            magnitude = CONTRAST_PIVOT * (np.abs(luma) / CONTRAST_PIVOT) ** params.contrast
            contrasted = np.copysign(magnitude, luma)
        # Shift luminance while preserving chroma, as in the Rome experiment.
        mapped = np.interp(contrasted, x, y).astype(np.float32)
        mapped += contrasted - np.clip(contrasted, 0, 1)
        residual = balanced - luma[..., None]
        if use_wheels or bands:
            graded = mapped[..., None] + residual
            if use_wheels:
                apply_wheels(graded, mapped, offsets, params.three_way.balance, params.three_way.blend)
            if bands:
                apply_hsl(graded, bands)
            if params.saturation != 1:
                graded_luma = (graded @ LUMA)[..., None]
                graded = graded_luma + (graded - graded_luma) * params.saturation
            result[rows] = graded
        else:
            # Keep the original arithmetic for revisions with neutral wheels and HSL.
            result[rows] = mapped[..., None] + residual * params.saturation
    return result
