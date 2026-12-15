"""Check grading controls on synthetic linear RGB patches and TIFF revisions."""

import json

import cv2
import numpy as np
from pydantic import ValidationError
import pytest

from aim_mcp import images, recipes
from aim_mcp.color import LUMA, apply_grade, srgb_transfer
from aim_mcp.controls import GradeParams, Region
from aim_mcp.measure import region_color, region_delta
from test_aim_mcp import json_result, server


def grays(*values):
    return np.repeat(np.array([values], dtype=np.float32)[..., None], 3, axis=-1)


def display(rgb):
    return np.clip(srgb_transfer(rgb, encode=True), 0, 1)


def write_tiff(path):
    rgb = grays(0.08, 0.18, 0.55, 0.9)
    rgb[0, 2] = [0.55, 0.20, 0.1]
    assert cv2.imwrite(str(path), np.rint(display(rgb)[..., ::-1] * 65535).astype(np.uint16))


def test_identity():
    # Include signed and over-range values as well as more than one render chunk.
    rng = np.random.default_rng(42)
    rgb = rng.uniform(-0.2, 1.5, (135, 19, 3)).astype(np.float32)
    result = apply_grade(rgb, GradeParams())
    np.testing.assert_allclose(result, rgb, rtol=0, atol=2e-7)
    np.testing.assert_array_equal(result, apply_grade(rgb, GradeParams()))


def test_contrast_spreads_luminance_and_anchors_mid_gray():
    rgb = grays(0, 0.09, 0.18, 0.36)
    result = apply_grade(rgb, GradeParams(contrast=2))
    luma = (result @ LUMA)[0]
    np.testing.assert_allclose(luma, [0, 0.045, 0.18, 0.72], rtol=0, atol=1e-7)
    assert np.ptp(luma[1:]) > np.ptp((rgb @ LUMA)[0, 1:])


def test_output_black_and_white_points():
    rgb = grays(-0.25, 0, 0.25, 0.5, 1, 1.25)
    result = apply_grade(rgb, GradeParams(black_point=0.1, white_point=0.9))
    np.testing.assert_allclose(result, grays(-0.1, 0.1, 0.3, 0.5, 0.9, 1.1), rtol=0, atol=2e-7)


@pytest.mark.parametrize(("wheel", "target"), [("shadows", 0), ("midtones", 1), ("highlights", 2)])
def test_wheel_chroma_is_local_to_its_luminance_zone(wheel, target):
    rgb = grays(0.08, 0.50, 0.92)
    result = apply_grade(rgb, GradeParams(three_way={wheel: {"hue": 25, "chroma": 1}}))
    shown = display(result)
    np.testing.assert_allclose(result @ LUMA, rgb @ LUMA, rtol=0, atol=1e-7)
    for index in range(rgb.shape[1]):
        lch = region_color(shown[:, index:index + 1])["lab"]["lch"]
        if index == target:
            assert lch["C*"] > 3
            assert 15 < lch["hue_degrees"] < 90
        else:
            assert lch["C*"] < 0.01
            np.testing.assert_allclose(result[:, index], rgb[:, index], rtol=0, atol=1e-7)


def test_wheel_blend_balance_and_global_lift():
    rgb = grays(0.25, 0.30, 0.5, 0.75)
    settings = {
        "shadows": {"lift": 0.10}, "midtones": {"lift": 0.20}, "highlights": {"lift": 0.30},
        "global_wheel": {"lift": 0.02},
    }
    result = apply_grade(rgb, GradeParams(three_way=settings | {"blend": 0}))
    np.testing.assert_allclose(result, grays(0.42, 0.52, 0.72, 1.02), rtol=0, atol=2e-7)
    wider = apply_grade(rgb, GradeParams(three_way=settings | {"blend": 1}))
    assert wider[0, 1, 0] < result[0, 1, 0]
    shifted = apply_grade(rgb, GradeParams(three_way=settings | {"balance": 1, "blend": 0}))
    np.testing.assert_allclose(shifted, grays(0.37, 0.42, 0.72, 0.97), rtol=0, atol=2e-7)


def test_hsl_red_hue_shift_leaves_blue_and_gray_unchanged():
    rgb = np.array([[[0.55, 0.08, 0.06], [0.02, 0.06, 0.55], [0.3, 0.3, 0.3]]], dtype=np.float32)
    result = apply_grade(rgb, GradeParams(hsl={"red": {"hue_shift": 30}}))
    before, after = display(rgb), display(result)
    region = Region(x=0, y=0, width=1, height=1)
    red_before = region_color(before[:, :1])["lab"]["lch"]["hue_degrees"]
    red_after = region_color(after[:, :1])["lab"]["lch"]["hue_degrees"]
    assert 15 < (red_after - red_before) % 360 < 60
    assert region_delta(before[:, :1], after[:, :1], region)["mean"] > 5
    for index in (1, 2):
        assert region_delta(before[:, index:index + 1], after[:, index:index + 1], region)["mean"] < 0.01


def test_hsl_chroma_and_lightness_with_wheels_across_chunks():
    rgb = np.broadcast_to(np.array([0.55, 0.08, 0.06], dtype=np.float32), (260, 3, 3))
    wheels = {"global_wheel": {"lift": 0.01}}
    params = GradeParams(three_way=wheels, hsl={"red": {"saturation": 0.5, "luminance": 0.05}})
    reference = apply_grade(rgb, GradeParams(three_way=wheels))
    result = apply_grade(rgb, params)
    np.testing.assert_array_equal(result, apply_grade(rgb, params))
    np.testing.assert_allclose(result, np.broadcast_to(result[:1, :1], rgb.shape), rtol=0, atol=2e-7)
    before = region_color(display(reference))["lab"]["lch"]
    after = region_color(display(result))["lab"]["lch"]
    assert after["C*"] < 0.75 * before["C*"]
    assert after["L*"] > before["L*"] + 3


@pytest.mark.parametrize(("params", "message"), [
    ({"black_point": 0.7, "white_point": 0.6}, "white_point must be greater"),
    ({"black_point": 0.7, "white_point": 0.7}, "white_point must be greater"),
    ({"three_way": {"highlights": {"hue": 361}}}, "hue"),
    ({"three_way": {"shadows": {"chroma": True}}}, "chroma"),
    ({"three_way": {"blend": "0.5"}}, "blend"),
    ({"hsl": {"red": {"hue_shift": -181}}}, "hue_shift"),
    ({"hsl": {"blue": {"luminance": float("nan")}}}, "luminance"),
    ({"hsl": {"orange": {"lightness": 0.1}}}, "lightness"),
    ({"expsoure": 0.2}, "expsoure"),
])
def test_invalid_controls(params, message):
    with pytest.raises(ValidationError, match=message):
        GradeParams.model_validate(params)


def test_staged_tools_apply_correction_before_grading_and_patch_nested_controls(tmp_path, monkeypatch):
    source = tmp_path / "stages.tif"
    write_tiff(source)
    monkeypatch.setenv("AIM_GRADES_DIR", str(tmp_path / "grades"))
    with server(tmp_path) as call:
        capabilities = json_result(call("inspect_image", path=str(source)))["capabilities"]
        assert capabilities["order"] == [
            "correct.exposure", "correct.temperature", "correct.tint", "correct.black_point",
            "correct.white_point", "grade.contrast", "grade.tone_curve", "grade.three_way",
            "grade.hsl", "grade.saturation",
        ]
        assert capabilities["params"]["properties"]["contrast"]["minimum"] == 0.25
        assert capabilities["staged_params"]["$defs"]["Wheel"]["properties"]["hue"]["maximum"] == 360
        recipe = json_result(call("create_grade", path=str(source), params={
            "correct": {"exposure": 1}, "grade": {"contrast": 2},
        }))
        revision_id = recipe["revision_id"]
        assert recipe["schema_version"] == 2
        linear = images.read_linear(source, recipe["input_color_space"]["interpretation"])
        sample = (linear @ LUMA)[0, 0]
        expected = (2 * sample) ** 2 / 0.18
        reverse = 2 * sample ** 2 / 0.18
        actual = (images.render_linear(recipe) @ LUMA)[0, 0]
        assert actual == pytest.approx(expected, abs=1e-7)
        assert abs(actual - reverse) > 0.05

        staged = json_result(call("update_grade", revision_id=revision_id, params={
            "grade": {"three_way": {"shadows": {"hue": 85, "chroma": 0.2}}},
        }))
        flat = json_result(call("update_grade", revision_id=staged["revision_id"], params={
            "three_way": {"shadows": {"lift": 0.01}},
        }))
        shadows = flat["params"]["grade"]["three_way"]["shadows"]
        assert shadows == {"hue": 85, "chroma": 0.2, "lift": 0.01}
        assert flat["params"]["correct"]["exposure"] == 1
        for changes, message in [
            ({"correct": {"tint": 0}, "contrast": 2}, "either flat params or correct/grade"),
            ({"correct": {"black_point": 0.9, "white_point": 0.8}}, "white_point must be greater"),
            ({"correct": {"contrast": 2}}, "contrast"),
        ]:
            invalid = call("update_grade", revision_id=revision_id, params=changes)
            assert invalid["isError"] and message in invalid["content"][0]["text"]
        assert len(list((tmp_path / "grades/stages").glob("rev-*.json"))) == 3


def test_version_one_flat_revision_renders_with_original_arithmetic(tmp_path, monkeypatch):
    source = tmp_path / "legacy.tif"
    write_tiff(source)
    monkeypatch.setenv("AIM_GRADES_DIR", str(tmp_path / "grades"))
    baseline = recipes.create(source, GradeParams(), "sRGB")
    legacy = recipes.save(source.stem, baseline | {
        "schema_version": 1, "params": {
            "exposure": 0.5, "temperature": 20, "tint": -10, "saturation": 1.4,
            "tone_curve": [{"x": 0, "y": 0.02}, {"x": 0.4, "y": 0.5}, {"x": 1, "y": 0.9}],
        },
    })
    linear = images.read_linear(source, legacy["input_color_space"]["interpretation"])
    # Evaluate the v1 transform independently, including samples above the curve domain.
    gains = np.exp2(np.array([0.075, 0.025, -0.125], dtype=np.float32))
    gains *= 2 ** 0.5 / (gains @ LUMA)
    balanced = linear * gains
    luma = balanced @ LUMA
    mapped = np.interp(luma, [0, 0.4, 1], [0.02, 0.5, 0.9]).astype(np.float32)
    mapped += luma - np.clip(luma, 0, 1)
    expected = mapped[..., None] + (balanced - luma[..., None]) * 1.4

    migrated = recipes.load(legacy["revision_id"])
    assert migrated["schema_version"] == 2
    np.testing.assert_array_equal(images.render_linear(migrated), expected)
    child = recipes.update(legacy["revision_id"], {}, None)
    assert child["parent_revision_id"] == legacy["revision_id"]
    np.testing.assert_array_equal(images.render_linear(child), expected)
    stored = tmp_path / "grades" / legacy["revision_id"]
    assert json.loads(stored.read_text()) == legacy
