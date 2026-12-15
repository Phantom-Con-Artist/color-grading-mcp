"""Immutable on-disk recipe revisions."""

import fcntl
import json
import os
from pathlib import Path
import re
import tempfile

from .color import DISPLAY_TRANSFORM, WORKING_SPACE
from .controls import GradeParams, StagedParams, patch_grade
from .images import RAW_PROFILE, digest, engine_versions, inspect

PROJECT = Path(__file__).resolve().parents[1]
REVISION = re.compile(r"rev-([1-9][0-9]*)\.json")
SCHEMA_VERSION = 2


def grades_root():
    return Path(os.environ.get("AIM_GRADES_DIR", PROJECT / "grades")).expanduser().resolve()


def grade_directory(stem):
    if stem in {"", ".", ".."} or Path(stem).name != stem:
        raise ValueError("Invalid image stem in revision ID")
    directory = grades_root() / stem
    if directory.is_symlink():
        raise ValueError("Grade directories must not be symlinks")
    return directory


def json_text(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def save(stem, recipe):
    directory = grade_directory(stem)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        numbers = [int(match[1]) for file in directory.iterdir() if (match := REVISION.fullmatch(file.name))]
        filename = f"rev-{max(numbers, default=0) + 1}.json"
        revision = {**recipe, "revision_id": f"{stem}/{filename}"}
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            data = Path(staging) / filename
            data.write_text(json_text(revision), encoding="utf-8")
            os.link(data, directory / filename)
    return revision


def load(revision_id):
    stem, separator, filename = revision_id.partition("/")
    if not separator or not REVISION.fullmatch(filename):
        raise ValueError("Expected revision ID in the form <image-stem>/rev-N.json")
    file = grade_directory(stem) / filename
    if file.is_symlink() or not file.is_file():
        raise ValueError(f"Unknown revision {revision_id!r}")
    recipe = json.loads(file.read_text(encoding="utf-8"))
    if recipe.get("schema_version") not in (1, SCHEMA_VERSION) or recipe.get("revision_id") != revision_id:
        raise ValueError(f"Invalid or unsupported recipe {revision_id!r}")
    if recipe["schema_version"] == 1:
        params = GradeParams.model_validate(recipe["params"])
        return recipe | {"schema_version": SCHEMA_VERSION, "params": params.staged_dump()}
    return recipe


def create(path, params, output_profile):
    metadata = inspect(path)
    source = Path(metadata["path"])
    backend = metadata["backend"]
    engine = {"backend": backend, "versions": engine_versions(backend)}
    if backend == "rawtherapee":
        engine["raw_pp3"] = RAW_PROFILE
    return save(source.stem, {
        "schema_version": SCHEMA_VERSION,
        "source": {"path": str(source), "sha256": digest(source), "format": metadata["format"]},
        "engine": engine,
        "input_color_space": metadata["input_color_space"],
        "detected_profile": metadata["detected_profile"],
        "working_space": WORKING_SPACE,
        "display_transform": DISPLAY_TRANSFORM,
        "output_profile": output_profile,
        "params": params.staged_dump(),
        "parent_revision_id": None,
    })


def update(revision_id, changes, output_profile):
    parent = load(revision_id)
    params = patch_grade(StagedParams.model_validate(parent["params"]).flatten(), changes)
    return save(revision_id.split("/")[0], {
        **parent,
        "params": params.staged_dump(),
        "output_profile": output_profile if output_profile is not None else parent["output_profile"],
        "parent_revision_id": revision_id,
    })
