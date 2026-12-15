"""ICC interpretation, OCIO transfer, and the shared floating-point grade."""

import ctypes as ct
from functools import cache
from pathlib import Path

import numpy as np
import PyOpenColorIO as ocio

from .controls import GradeParams

WORKING_SPACE = "Linear Rec.709 (sRGB)"
DISPLAY_TRANSFORM = "sRGB transfer (D65), AIM v1"
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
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


def apply_grade(rgb, params: GradeParams):
    result = np.empty_like(rgb)
    warm, tint = params.temperature / 100, params.tint / 100
    gains = np.exp2(np.array([0.5 * warm + 0.25 * tint, -0.25 * tint,
                              -0.5 * warm + 0.25 * tint], dtype=np.float32))
    gains *= 2 ** params.exposure / (gains @ LUMA)
    x, y = zip(*[(point.x, point.y) for point in params.tone_curve])
    for start in range(0, len(rgb), 128):
        rows = slice(start, start + 128)
        balanced = rgb[rows] * gains
        luma = balanced @ LUMA
        # Shift luminance while preserving chroma, as in the Rome experiment.
        mapped = np.interp(luma, x, y).astype(np.float32)
        mapped += luma - np.clip(luma, 0, 1)
        result[rows] = mapped[..., None] + (balanced - luma[..., None]) * params.saturation
    return result
