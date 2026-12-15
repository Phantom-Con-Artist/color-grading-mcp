"""Validate the measurement tools against synthetic full-resolution TIFF targets."""

import math

import cv2
import numpy as np
import pytest
from skimage.color import deltaE_ciede2000, rgb2lab

from aim_mcp import preview, recipes
from aim_mcp.controls import GradeParams, Region
from test_aim_mcp import json_result, server


def write_tiff(path, srgb):
    pixels = np.rint(np.asarray(srgb)[..., ::-1] * 65535).astype(np.uint16)
    assert cv2.imwrite(str(path), pixels)


def encode_srgb(linear):
    linear = np.asarray(linear)
    return np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)


def whole_image():
    return Region(x=0, y=0, width=1, height=1)


@pytest.fixture
def raster_grade(tmp_path, monkeypatch):
    monkeypatch.setenv("AIM_GRADES_DIR", str(tmp_path / "grades"))

    def create(name, srgb, output_profile="sRGB", **params):
        path = tmp_path / f"{name}.tif"
        write_tiff(path, srgb)
        return recipes.create(path, GradeParams(**params), output_profile)

    return create


def test_neutral_ramp_and_delta_e(raster_grade):
    ramp = np.linspace(0, 1, 17)
    srgb = np.broadcast_to(encode_srgb(ramp)[None, :, None], (3, ramp.size, 3))
    baseline = raster_grade("ramp", srgb)
    identical = recipes.update(baseline["revision_id"], {}, None)
    darker = recipes.update(baseline["revision_id"], {"exposure": -1.0}, None)

    neutral = preview.measure_region(baseline, whole_image(), identical)
    assert neutral["pixel_count"] == 3 * ramp.size
    assert neutral["lab"]["neutral_drift"] == neutral["lab"]["lch"]["C*"]
    # scikit-image's rounded XYZ matrix produces up to about 0.0053 C* at D65 white.
    assert neutral["lab"]["neutral_drift"] == pytest.approx(0, abs=0.006)
    assert neutral["lab"]["lch"]["hue_degrees"] is None
    assert neutral["skin_tone_line"]["deviation_degrees"] is None
    assert neutral["delta_e2000"]["mean"] == neutral["delta_e2000"]["p95"] == 0

    report = preview.measure_region(baseline, whole_image(), darker)["delta_e2000"]
    expected_srgb = np.repeat(encode_srgb(ramp * 0.5)[:, None], 3, axis=1)
    expected = deltaE_ciede2000(rgb2lab(srgb), rgb2lab(np.broadcast_to(expected_srgb, srgb.shape)))
    assert report["mean"] == pytest.approx(expected.mean(), abs=0.002)
    assert report["p95"] == pytest.approx(np.percentile(expected, 95), abs=0.002)
    assert report["comparison_revision_id"] == darker["revision_id"]
    assert report["pixel_count"] == 3 * ramp.size
    assert report["color_space"].startswith("CIELAB")
    assert "after sRGB display transfer and clamp" in report["stage"]


def test_primary_secondary_patches_and_scopes(raster_grade):
    patches = np.array([
        [1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 1, 1], [1, 0, 1], [1, 1, 0],
    ])
    expected_lab = [
        (53.24, 80.09, 67.20), (87.73, -86.18, 83.18), (32.30, 79.19, -107.86),
        (91.11, -48.09, -14.13), (60.32, 98.23, -60.82), (97.14, -21.55, 94.48),
    ]
    # Pad with red so the thumbnail downsizes and red has a unique vectorscope count.
    srgb = np.tile(np.repeat(np.vstack([patches, patches[0], patches[0]]), 16, axis=0), (5, 1, 1))
    grade = raster_grade("patches", srgb)
    for index, expected in enumerate(expected_lab):
        region = Region(x=index / 8, y=0, width=1 / 8, height=1)
        report = preview.measure_region(grade, region)
        mean = report["lab"]["mean"]
        assert [mean[key] for key in ("L*", "a*", "b*")] == pytest.approx(expected, abs=0.02)
        assert report["pixel_count"] == 80
        assert report["lab"]["lch"]["C*"] == pytest.approx(math.hypot(*expected[1:]), abs=0.02)
        expected_hue = math.degrees(math.atan2(expected[2], expected[1])) % 360
        assert report["lab"]["lch"]["hue_degrees"] == pytest.approx(expected_hue, abs=0.02)

    thumbnail, report, _ = preview.preview(grade, 64)
    assert thumbnail.shape[1] == 64
    scopes = report["measurements"]
    assert scopes["dimensions"] == {"width": 128, "height": 5}
    vectorscope = scopes["vectorscope"]
    assert vectorscope["color_space"].startswith("CIELAB")
    assert "after sRGB display transfer and clamp" in vectorscope["stage"]
    assert np.shape(vectorscope["counts"]) == (32, 32)
    # Red's a*=80.09 and b*=67.20 land in [80,88) and [64,72), respectively.
    assert vectorscope["counts"][24][26] == 3 * 80
    assert sum(map(sum, vectorscope["counts"])) == 640
    parade = scopes["rgb_parade"]
    assert len(parade["bin_edges"]) == 65
    assert parade["color_space"] == "sRGB (D65)"
    assert "before clamp" in parade["stage"]
    for channel, illuminated in {"R": 5, "G": 3, "B": 3}.items():
        counts = parade["counts"][channel]
        assert len(counts) == 64 and all(isinstance(count, int) for count in counts)
        assert sum(counts) == 640
        assert counts[-1] == 80 * illuminated
        stats = scopes["channel_statistics"]["channels"][channel]
        assert stats["mean"] == pytest.approx(illuminated / 8, abs=5e-5)
        assert stats["percentiles"] == pytest.approx({
            "1": 0, "10": 0, "50": float(illuminated > 4), "90": 1, "99": 1,
        }, abs=5e-5)


def test_skin_reference_and_tool_validation(tmp_path):
    # Construct the patch by inverting BT.601 Y'UV at Y'=0.5 and a 123-degree hue.
    theta = math.radians(123)
    u, v = 0.15 * math.cos(theta), 0.15 * math.sin(theta)
    red, blue = 0.5 + v / 0.877, 0.5 + u / 0.492
    green = (0.5 - 0.299 * red - 0.114 * blue) / 0.587
    source = tmp_path / "skin.tif"
    write_tiff(source, [[[red, green, blue], [1, 0, 0]]])
    with server(tmp_path) as call:
        grade = json_result(call("create_grade", path=str(source)))
        revision = grade["revision_id"]
        region = {"x": 0, "y": 0, "width": 0.5, "height": 1}
        skin = json_result(call("measure_region", revision_id=revision, region=region,
                                comparison_revision_id=revision))
        line = skin["skin_tone_line"]
        assert "Conventional" in line["reference"] and "-I" in line["reference"]
        assert line["reference_degrees"] == 123
        assert line["deviation_degrees"] == pytest.approx(0, abs=0.02)
        assert skin["delta_e2000"]["mean"] == 0
        red_patch = json_result(call("measure_region", revision_id=revision, region=region | {"x": 0.5}))
        red_hue = math.degrees(math.atan2(0.877 * (1 - 0.299), -0.492 * 0.299))
        assert red_patch["skin_tone_line"]["deviation_degrees"] == pytest.approx(123 - red_hue, abs=0.02)
        invalid_region = call("measure_region", revision_id=revision, region=region | {"x": 0.75})
        assert invalid_region["isError"] and "region must fit" in invalid_region["content"][0]["text"]
        invalid_params = call("create_grade", path=str(source), params={"saturation": 3})
        assert invalid_params["isError"] and "saturation" in invalid_params["content"][0]["text"]


def test_clipping_and_output_gamut(raster_grade):
    # +1 stop puts the first patch outside sRGB only and the second outside both gamuts.
    # The black and mid-gray patches stay in gamut, with black counting as clipped.
    patches = [[0.6, 0.2, 0.2], [0.2, 0.6, 0.2], [0, 0, 0], [0.25, 0.25, 0.25]]
    srgb = encode_srgb(np.repeat([patches], 4, axis=0))
    grade = raster_grade("clipped", srgb, exposure=1.0)
    adobe = recipes.update(grade["revision_id"], {}, "Adobe RGB (1998)")
    _, report = preview.compare(grade, adobe, 64, None)
    scopes = report["left"]["measurements"]
    clipping = scopes["clipping_percent"]
    assert clipping["highlight"] == 50
    assert clipping["shadow"] == 25
    stats = scopes["channel_statistics"]["channels"]
    for channel, highlight in {"R": 25, "G": 25, "B": 0}.items():
        assert stats[channel]["clipping_percent"] == {"highlight": highlight, "shadow": 25}
    gamut = scopes["out_of_gamut"]
    working = gamut["working_space"]
    assert working["per_channel_percent"] == {"R": 25, "G": 25, "B": 0}
    assert working["any_channel_percent"] == 50
    assert "before display transfer and clamping" in working["stage"]
    assert gamut["output_profile"]["any_channel_percent"] == 50
    adobe_gamut = report["right"]["measurements"]["out_of_gamut"]
    assert adobe_gamut["working_space"] == working
    assert adobe_gamut["output_profile"]["profile"] == "Adobe RGB (1998)"
    assert adobe_gamut["output_profile"]["any_channel_percent"] == 25


def test_negative_gamut_excursions(raster_grade):
    srgb = encode_srgb([[[0.35, 0.05, 0.05], [0.25, 0.25, 0.25]]])
    grade = raster_grade("saturated", srgb, "Adobe RGB (1998)", saturation=2.0)
    _, report, _ = preview.preview(grade, 64)
    gamut = report["measurements"]["out_of_gamut"]
    assert gamut["working_space"]["per_channel_percent"] == {"R": 0, "G": 50, "B": 50}
    assert gamut["working_space"]["any_channel_percent"] == 50
    assert gamut["output_profile"]["any_channel_percent"] == 50


def test_changed_source_fails_sha_check(raster_grade):
    grade = raster_grade("changed", [[[0.5, 0.5, 0.5]]])
    write_tiff(grade["source"]["path"], [[[0.25, 0.25, 0.25]]])
    with pytest.raises(ValueError, match="Source SHA-256 changed since"):
        preview.measure_region(grade, whole_image())
    with pytest.raises(ValueError, match="Source SHA-256 changed since"):
        preview.preview(grade, 64)
