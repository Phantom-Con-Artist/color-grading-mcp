"""AIM's local MCP tools."""

import asyncio
import hashlib
import os
import socket
from functools import wraps
from pathlib import Path
import tempfile

try:
    from mcp.server.mcpserver import MCPServer as FastMCP, Image
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # MCP SDK 1.x
    from mcp.server.fastmcp import FastMCP, Image
    from mcp.server.fastmcp.exceptions import ToolError

from . import images, preview, recipes
from .color import DISPLAY_TRANSFORM, GRADE_ORDER, PROFILES, WORKING_SPACE, icc_transform
from .controls import GradeParams, GradePatch, OutputProfile, PreviewSize, Region, StagedParams, patch_grade

mcp = FastMCP("AIM")


def report_input_errors(tool):
    @wraps(tool)
    def run(*args, **kwargs):
        try:
            return tool(*args, **kwargs)
        except (ValueError, OSError) as error:
            raise ToolError(str(error)) from error
    return run


@mcp.tool()
@report_input_errors
def inspect_image(path: str) -> dict:
    """Inspect a RAW, JPEG or TIFF source and list the controls its backend accepts."""
    return images.inspect(path) | {
        "capabilities": {
            "params": GradeParams.model_json_schema(),
            "staged_params": StagedParams.model_json_schema(),
            "order": GRADE_ORDER,
            "output_profiles": list(PROFILES),
            "working_space": WORKING_SPACE,
            "display_transform": DISPLAY_TRANSFORM,
        }
    }


@mcp.tool()
@report_input_errors
def create_grade(
    path: str, params: GradePatch | None = None, output_profile: OutputProfile = "sRGB"
) -> dict:
    """Save a new revision with flat params or correct/grade stage params and defaults."""
    return recipes.create(path, patch_grade(GradeParams(), params or {}), output_profile)


@mcp.tool()
@report_input_errors
def update_grade(
    revision_id: str, params: GradePatch | None = None, output_profile: OutputProfile | None = None
) -> dict:
    """Save a child revision using either flat params or correct/grade stage patches. See inspect_image for controls."""
    return recipes.update(revision_id, params or {}, output_profile)


@mcp.tool(structured_output=False)
@report_input_errors
def render_preview(revision_id: str, max_size: PreviewSize = 1024) -> list:
    """Return an sRGB JPEG with full-resolution luma and RGB statistics, scopes and gamut percentages."""
    rgb, report, _ = preview.preview(recipes.load(revision_id), max_size)
    return [Image(data=images.jpeg_preview(rgb), format="jpeg"), recipes.json_text(report)]


@mcp.tool(structured_output=False)
@report_input_errors
def compare_grades(
    left_revision_id: str, right_revision_id: str, max_size: PreviewSize = 768,
    regions: dict[str, Region] | None = None,
) -> list:
    """Return a side-by-side JPEG, both scope reports, clipping and luma deltas, and optional regional CIEDE2000."""
    rgb, report = preview.compare(
        recipes.load(left_revision_id), recipes.load(right_revision_id), max_size, regions
    )
    return [Image(data=images.jpeg_preview(rgb), format="jpeg"), recipes.json_text(report)]


@mcp.tool()
@report_input_errors
def measure_region(
    revision_id: str, region: Region, comparison_revision_id: str | None = None,
) -> dict:
    """Measure a normalized rectangle's Lab, LCh, neutral drift and skin-line deviation.

    Optionally report per-pixel CIEDE2000 against the same region in a second revision of the source.
    """
    recipe = recipes.load(revision_id)
    comparison = recipes.load(comparison_revision_id) if comparison_revision_id is not None else None
    return preview.measure_region(recipe, region, comparison)


@mcp.tool()
@report_input_errors
def export_image(
    revision_id: str, destination: str, output_profile: OutputProfile | None = None
) -> dict:
    """Export a JPEG or 16-bit TIFF with an embedded ICC profile and a recipe sidecar. Destination paths must be new."""
    recipe = recipes.load(revision_id)
    target = Path(destination).expanduser().absolute()
    sidecar = target.with_name(target.name + ".json")
    suffix = target.suffix.lower()
    jpeg = suffix in {".jpg", ".jpeg"}
    if not jpeg and suffix not in {".tif", ".tiff"}:
        raise ValueError("Export destination must end in .jpg, .jpeg, .tif or .tiff")
    for path in (target, sidecar):
        if path.exists() or path.is_symlink():
            raise ValueError(f"Export destination already exists: {path}")
    profile_name = output_profile if output_profile is not None else recipe["output_profile"]
    profile = PROFILES[profile_name].read_bytes()
    rgb = icc_transform(images.render_linear(recipe), profile, encode=True)
    report = {
        "recipe": recipe, "engine_versions": images.engine_versions(recipe["engine"]["backend"]),
        "export": {"path": str(target), "format": "JPEG" if jpeg else "TIFF",
                   "bit_depth": 8 if jpeg else 16, "output_profile": profile_name,
                   "icc_sha256": hashlib.sha256(profile).hexdigest()},
    }
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".aim-export-") as folder:
        staged_image = Path(folder) / target.name
        staged_json = Path(folder) / sidecar.name
        images.write_image(staged_image, rgb, profile, jpeg=jpeg)
        staged_json.write_text(recipes.json_text(report), encoding="utf-8")
        os.link(staged_image, target)
        try:
            os.link(staged_json, sidecar)
        except OSError:
            target.unlink()
            raise
    return report | {"sidecar_path": str(sidecar)}


def run_stdio():
    try:
        reader, writer = socket.socketpair()
        with reader, writer:
            writer.send(b"\0")
    except PermissionError:
        # Some local sandboxes block asyncio's socketpair wakeups from worker threads.
        async def run_with_timer():
            loop = asyncio.get_running_loop()

            def wake():
                nonlocal timer
                timer = loop.call_later(0.05, wake)

            timer = loop.call_later(0.05, wake)
            try:
                await mcp.run_stdio_async()
            finally:
                timer.cancel()

        asyncio.run(run_with_timer())
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    run_stdio()
