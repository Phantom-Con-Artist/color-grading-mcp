"""Exercise the photo tools through the same stdio transport a client uses."""

import base64
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import select
import subprocess

import cv2
import numpy as np
import OpenImageIO as oiio

from aim_mcp.color import PROFILES, srgb_transfer
from aim_mcp.images import digest, read_linear, write_image

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "samples/raw/backlit-ice.ARW"
TOOLS = {
    "inspect_image", "create_grade", "update_grade", "render_preview", "compare_grades",
    "measure_region", "export_image",
}


@contextmanager
def server(workspace):
    with subprocess.Popen(
        [ROOT / "aim-mcp"], cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, "AIM_GRADES_DIR": str(workspace / "grades")},
    ) as process:
        next_id = 0

        def send(message):
            process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            process.stdin.flush()

        def request(method, params=None):
            nonlocal next_id
            next_id += 1
            send({"id": next_id, "method": method, "params": params or {}})
            while True:
                assert select.select([process.stdout], [], [], 200)[0], f"No response to {method}"
                line = process.stdout.readline()
                assert line, f"Server closed stdout while handling {method}"
                reply = json.loads(line)
                if reply.get("id") == next_id:
                    assert "error" not in reply, reply
                    return reply["result"]
        try:
            initialized = request("initialize", {
                "protocolVersion": "2025-11-25", "capabilities": {},
                "clientInfo": {"name": "aim-tests", "version": "1"},
            })
            assert initialized["serverInfo"]["name"] == "AIM"
            send({"method": "notifications/initialized"})
            assert {tool["name"] for tool in request("tools/list")["tools"]} == TOOLS
            print("MCP initialize", initialized["protocolVersion"], "tools/list", ", ".join(sorted(TOOLS)))
            yield lambda name, **args: request("tools/call", {"name": name, "arguments": args})
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()


def json_result(result):
    assert not result.get("isError"), result
    return json.loads(next(block["text"] for block in result["content"] if block["type"] == "text"))


def preview_result(result, path, size):
    report = json_result(result)
    image = next(block for block in result["content"] if block["type"] == "image")
    assert image["mimeType"] == "image/jpeg"
    data = base64.b64decode(image["data"])
    decoded = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[:2] == size
    path.write_bytes(data)
    path.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def test_backlit_ice_stdio(tmp_path):
    sha256 = digest(RAW)
    with server(tmp_path) as call:
        inspection = json_result(call("inspect_image", path=str(RAW)))
        assert inspection["format"] == "ARW"
        assert inspection["width"] == 6048
        assert inspection["input_color_space"]["assumed"]
        assert inspection["capabilities"]["params"]["properties"]["exposure"]["maximum"] == 5
        bright = json_result(call("create_grade", path=str(RAW), params={"exposure": 2.0}))
        dark = json_result(call("update_grade", revision_id=bright["revision_id"], params={"exposure": -1.0}))
        assert dark["parent_revision_id"] == bright["revision_id"]
        assert bright["source"]["sha256"] == dark["source"]["sha256"] == sha256
        invalid = call("update_grade", revision_id=bright["revision_id"], params={"exposure": 9})
        assert invalid["isError"] and "exposure" in invalid["content"][0]["text"]
        assert len(list((tmp_path / "grades/backlit-ice").glob("rev-*.json"))) == 2
        bright_preview = preview_result(
            call("render_preview", revision_id=bright["revision_id"], max_size=480),
            tmp_path / "bright.jpg", (320, 480),
        )
        dark_preview = preview_result(
            call("render_preview", revision_id=dark["revision_id"], max_size=480),
            tmp_path / "dark.jpg", (320, 480),
        )
        compared = preview_result(
            call("compare_grades", left_revision_id=bright["revision_id"], right_revision_id=dark["revision_id"],
                 max_size=480, regions={"ice": {"x": 0.4, "y": 0.4, "width": 0.03, "height": 0.03}}),
            tmp_path / "comparison.jpg", (320, 960),
        )
        assert compared["left"]["measurements"] == bright_preview["measurements"]
        assert compared["right"]["measurements"] == dark_preview["measurements"]
        assert bright_preview["display_transform"] == dark_preview["display_transform"]
        assert bright_preview["revision_id"] == bright["revision_id"]
        assert dark_preview["revision_id"] == dark["revision_id"]
        scopes = bright_preview["measurements"]
        assert sum(scopes["histogram"]["counts"]) == scopes["dimensions"]["width"] * scopes["dimensions"]["height"]
        assert scopes["clipping_percent"]["color_space"] == "sRGB (D65)"
        assert "before clamp" in scopes["clipping_percent"]["stage"]
        bright_clip = scopes["clipping_percent"]["highlight"]
        dark_clip = dark_preview["measurements"]["clipping_percent"]["highlight"]
        assert bright_clip > dark_clip
        assert compared["deltas_right_minus_left"]["clipping_percentage_points"]["values"]["highlight"] == dark_clip - bright_clip
        assert compared["regions"]["ice"]["mean"] > 0
        assert digest(RAW) == sha256
        print(f"RAW clipping {bright_clip:.6f}% -> {dark_clip:.6f}%, artifacts {tmp_path}")


def test_neutral_ramp_and_saturated_patches(tmp_path):
    ramp = np.repeat(np.linspace(0, 1, 11, dtype=np.float32)[:, None], 3, axis=1)
    patches = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0]], np.float32)
    linear = np.concatenate([ramp, patches])[None, ...]
    expected = np.where(linear <= .0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - .055)
    encoded = srgb_transfer(linear, encode=True)
    np.testing.assert_allclose(encoded, expected, atol=5e-5)
    np.testing.assert_allclose(srgb_transfer(encoded, encode=False), linear, atol=8e-5)

    source = tmp_path / "patches.tif"
    write_image(source, encoded, PROFILES["sRGB"].read_bytes(), jpeg=False)
    with server(tmp_path) as call:
        inspect = json_result(call("inspect_image", path=str(source)))
        assert inspect["detected_profile"]["icc_sha256"] == digest(PROFILES["sRGB"])
        assert not inspect["input_color_space"]["assumed"]
        recipe = json_result(call("create_grade", path=str(source)))
        for filename, profile, bits in [
            ("export.tif", "Adobe RGB (1998)", 16), ("export.jpg", "sRGB", 8)
        ]:
            destination = tmp_path / filename
            exported = json_result(call("export_image", revision_id=recipe["revision_id"],
                                        destination=str(destination), output_profile=profile))
            with closing(oiio.ImageInput.open(str(destination))) as reader:
                assert reader.spec().format == (oiio.UINT16 if bits == 16 else oiio.UINT8)
                assert bytes(reader.spec().getattribute("ICCProfile")) == PROFILES[profile].read_bytes()
            sidecar = json.loads(Path(exported["sidecar_path"]).read_text())
            assert sidecar["recipe"] == recipe and sidecar["export"]["bit_depth"] == bits
            assert sidecar["engine_versions"] == recipe["engine"]["versions"]
            if bits == 16:
                np.testing.assert_allclose(read_linear(destination, "embedded ICC"), linear, atol=2e-4)
        failed = call("export_image", revision_id=recipe["revision_id"], destination=str(source))
        assert failed["isError"] and "already exists" in failed["content"][0]["text"]
