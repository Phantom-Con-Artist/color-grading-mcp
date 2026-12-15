"""Image inspection, RAW development, and color-managed raster I/O."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from functools import cache

import cv2
import numpy as np
import OpenImageIO as oiio
import PyOpenColorIO as ocio

from .color import PROFILES, apply_grade, icc_transform, lcms, srgb_transfer
from .controls import GradeParams, StagedParams

RAW_FORMATS = {
    "3FR", "ARW", "CR2", "CR3", "DNG", "ERF", "IIQ", "KDC", "MEF", "MOS", "MRW",
    "NEF", "NRW", "ORF", "PEF", "RAF", "RAW", "RW2", "SR2", "SRW", "X3F",
}
# Seeded from experiments/test-1/profiles/baseline.pp3 and the Rome renderer.
RAW_PROFILE = """[Exposure]
Auto=false
Compensation=0
Contrast=0
Saturation=0

[White Balance]
Enabled=true
Setting=Camera

[Color Management]
OutputProfile=RTv4_Large
"""


def command(*args, allowed=(0,), **kwargs):
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180, **kwargs
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"Could not run {args[0]}: {error}") from error
    if result.returncode not in allowed:
        detail = (result.stderr.strip() or result.stdout.strip())[-2000:]
        raise ValueError(f"{args[0]} failed ({result.returncode}): {detail}")
    return result.stdout or result.stderr


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def image_input(path):
    config = oiio.ImageSpec()
    config.attribute("oiio:UnassociatedAlpha", 1)
    config.attribute("oiio:RawColor", 1)
    reader = oiio.ImageInput.open(str(path), config)
    if reader is None:
        raise ValueError(f"Could not open {path}: {oiio.geterror()}")
    return reader


def inspect(path):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Source must be a regular image file")
    tags = json.loads(command(
        "exiftool", "-j", "-G1", "-FileType", "-ImageWidth", "-ImageHeight", "-Make", "-Model",
        "-LensModel", "-LensID", "-ExposureTime", "-FNumber", "-ISO", "-FocalLength",
        "-DateTimeOriginal", "-ExposureCompensation", "-WhiteBalance", "-Orientation", "-ColorSpace",
        "-ProfileDescription", "-InteropIndex", str(path),
    ))[0]
    image_format = tags.pop("File:FileType", None)
    tags.pop("SourceFile", None)
    declared = tags.get("ExifIFD:ColorSpace")
    detected = {"exif_color_space": declared, "icc_description": tags.get("ICC_Profile:ProfileDescription")}
    if image_format in RAW_FORMATS or (image_format == "TIFF" and path.suffix.upper()[1:] in RAW_FORMATS):
        if image_format == "TIFF":
            image_format = path.suffix.upper()[1:]
        width = tags.get("SubIFD:ImageWidth", tags.get("IFD0:ImageWidth"))
        height = tags.get("SubIFD:ImageHeight", tags.get("IFD0:ImageHeight"))
        input_color = {
            "interpretation": "RawTherapee camera input profile (automatic)",
            "assumed": True,
            "reason": "The RAW sensor data is assigned a camera profile by RawTherapee; EXIF RGB describes a rendered image.",
        }
        backend = "rawtherapee"
    elif image_format in {"JPEG", "TIFF"}:
        with closing(image_input(path)) as reader:
            spec = reader.spec()
            width, height = spec.width, spec.height
            embedded = spec.getattribute("ICCProfile")
        if embedded is not None and len(embedded):
            detected["icc_sha256"] = hashlib.sha256(bytes(embedded)).hexdigest()
            input_color = {"interpretation": "embedded ICC", "assumed": False}
        elif declared == "sRGB":
            input_color = {"interpretation": "sRGB", "assumed": False}
        elif declared == "Adobe RGB" or tags.get("InteropIFD:InteropIndex", "").startswith("R03"):
            input_color = {"interpretation": "Adobe RGB (1998)", "assumed": False}
        else:
            input_color = {"interpretation": "sRGB", "assumed": True, "reason": "No supported ICC or EXIF color-space tag."}
        backend = "raster"
    else:
        raise ValueError(f"Unsupported source format {image_format!r}; expected camera RAW, JPEG or TIFF")
    return {
        "path": str(path), "format": image_format, "width": width, "height": height,
        "camera_metadata": tags, "detected_profile": detected,
        "input_color_space": input_color, "backend": backend,
    }


@cache
def rawtherapee_version():
    banner = command("rawtherapee-cli", "-v", allowed=(0, 255)).splitlines()[0]
    if not banner.startswith("RawTherapee, version "):
        raise ValueError(f"Could not identify RawTherapee version: {banner}")
    return banner.split(",")[1].strip().removeprefix("version ")


def engine_versions(backend):
    version = lcms().cmsGetEncodedCMMversion()
    versions = {
        "aim": "1.1.0", "numpy": np.__version__, "OpenColorIO": ocio.__version__,
        "OpenImageIO": oiio.VERSION_STRING, "LittleCMS": f"{version // 1000}.{version // 10 % 100}.{version % 10}",
    }
    if backend == "rawtherapee":
        versions["rawtherapee"] = rawtherapee_version()
    return versions


def read_linear(path, interpretation):
    with closing(image_input(path)) as reader:
        spec = reader.spec()
        width, height, channels = spec.width, spec.height, spec.nchannels
        names = list(spec.channelnames)
        alpha = spec.alpha_channel
        orientation = spec.get_int_attribute("Orientation", 1)
        embedded = spec.getattribute("ICCProfile")
        pixels = reader.read_image(oiio.FLOAT)
    if pixels is None:
        raise ValueError(f"Could not decode {path}")
    pixels = pixels.reshape(height, width, channels)
    if all(channel in names for channel in ("R", "G", "B")):
        indices = [names.index(channel) for channel in ("R", "G", "B")]
        rgb = pixels[..., :3] if indices == [0, 1, 2] else pixels[..., indices]
    elif channels == 1 or (channels == 2 and alpha == 1):
        rgb = pixels[..., :1]
    else:
        raise ValueError(f"Unsupported channel layout {names}; expected RGB or grayscale with optional alpha")
    if interpretation == "embedded ICC":
        if embedded is None or not len(embedded):
            raise ValueError(f"Expected an embedded ICC profile in {path}")
        linear = icc_transform(rgb, bytes(embedded))
    elif interpretation == "Adobe RGB (1998)":
        linear = icc_transform(rgb, PROFILES[interpretation].read_bytes())
    else:
        linear = srgb_transfer(np.repeat(rgb, 3, axis=-1) if rgb.shape[-1] == 1 else rgb, encode=False)
    if alpha >= 0:
        linear *= np.clip(pixels[..., alpha:alpha + 1], 0, 1)
    if not np.isfinite(linear).all():
        raise ValueError("Image contains non-finite pixel values")
    if orientation in (5, 6, 7, 8):
        linear = linear.swapaxes(0, 1)
    if orientation in (2, 3, 6, 7):
        linear = linear[:, ::-1]
    if orientation in (3, 4, 7, 8):
        linear = linear[::-1]
    return linear


def render_linear(recipe):
    if recipe["schema_version"] == 1:
        params = GradeParams.model_validate(recipe["params"])
    else:
        params = StagedParams.model_validate(recipe["params"]).flatten()
    source = Path(recipe["source"]["path"])
    expected = recipe["source"]["sha256"]
    if digest(source) != expected:
        raise ValueError(f"Source SHA-256 changed since {recipe['revision_id']} was created: {source}")
    if recipe["engine"]["backend"] == "rawtherapee":
        with tempfile.TemporaryDirectory(prefix="aim-raw-") as directory:
            pp3 = Path(directory) / "develop.pp3"
            raster = Path(directory) / "develop.tif"
            pp3.write_text(recipe["engine"]["raw_pp3"])
            command(
                "rawtherapee-cli", "-q", "-a", "-o", str(raster), "-p", str(pp3),
                "-t", "-b16", "-c", str(source), env={**os.environ, "OMP_NUM_THREADS": "3",
                     "RT_SETTINGS": str(Path(directory) / "settings"),
                     "RT_CACHE": str(Path(directory) / "cache")},
            )
            rgb = read_linear(raster, "embedded ICC")
    else:
        rgb = read_linear(source, recipe["input_color_space"]["interpretation"])
    if digest(source) != expected:
        raise ValueError(f"Source changed while rendering: {source}")
    return apply_grade(rgb, params)


def write_image(path, rgb, profile, *, jpeg):
    bits = 255 if jpeg else 65535
    dtype = np.uint8 if jpeg else np.uint16
    pixels = np.rint(np.clip(rgb, 0, 1) * bits).astype(dtype)
    height, width = pixels.shape[:2]
    spec = oiio.ImageSpec(width, height, 3, oiio.UINT8 if jpeg else oiio.UINT16)
    spec.attribute("ICCProfile", oiio.TypeDesc(f"uint8[{len(profile)}]"), profile)
    if jpeg:
        spec.attribute("CompressionQuality", 94)
        spec.attribute("jpeg:subsampling", "4:4:4")
    else:
        spec.attribute("compression", "zip")
    output = oiio.ImageOutput.create(str(path))
    if output is None:
        raise OSError(f"Could not create {path}: {oiio.geterror()}")
    try:
        if not output.open(str(path), spec) or not output.write_image(pixels):
            raise OSError(f"Could not write {path}: {output.geterror()}")
    finally:
        closed = output.close()
    if not closed:
        raise OSError(f"Could not close {path}: {output.geterror()}")


def jpeg_preview(rgb):
    bgr = np.rint(np.clip(rgb[..., ::-1], 0, 1) * 255).astype(np.uint8)
    success, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not success:
        raise OSError("Could not encode JPEG preview")
    return jpeg.tobytes()
