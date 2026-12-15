"""The controls shared by the RAW and raster renderers."""

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator


class Controls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class CurvePoint(Controls):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


Exposure = Annotated[float, Field(strict=True, ge=-5, le=5, description="Exposure in stops")]
Temperature = Annotated[float, Field(
    strict=True, ge=-100, le=100, description="Relative warm/cool adjustment, positive warms"
)]
Tint = Annotated[float, Field(
    strict=True, ge=-100, le=100, description="Relative green/magenta adjustment, positive adds magenta"
)]
Saturation = Annotated[float, Field(strict=True, ge=0, le=2, description="Chroma multiplier")]
ToneCurve = Annotated[list[CurvePoint], Field(
    min_length=2, max_length=16,
    description="Linear-luminance curve with increasing x from 0 to 1 and nondecreasing y",
)]


BlackPoint = Annotated[float, Field(ge=0, le=1, description="Output level for linear RGB 0")]
WhitePoint = Annotated[float, Field(ge=0, le=1, description="Output level for linear RGB 1; must exceed black_point")]
Contrast = Annotated[float, Field(
    ge=0.25, le=4, description="Power-law exponent on linear luminance around scene-linear mid-gray 0.18",
)]


class Wheel(Controls):
    hue: float = Field(0, ge=0, le=360, description="HSV hue angle in degrees, with 0 and 360 both red")
    chroma: float = Field(0, ge=0, le=1, description="Strength of the luma-neutral RGB offset")
    lift: float = Field(0, ge=-1, le=1, description="Additive linear Rec.709 luminance lift")


class ThreeWay(Controls):
    shadows: Wheel = Field(default_factory=Wheel)
    midtones: Wheel = Field(default_factory=Wheel)
    highlights: Wheel = Field(default_factory=Wheel)
    global_wheel: Wheel = Field(default_factory=Wheel, description="Unweighted wheel applied across all luminances")
    balance: float = Field(0, ge=-1, le=1, description="Positive moves both crossovers toward brighter values")
    blend: float = Field(0.5, ge=0, le=1, description="Widens the smooth luminance crossovers")


class HueBand(Controls):
    hue_shift: float = Field(0, ge=-180, le=180, description="Additive OKLCh hue shift in degrees")
    saturation: float = Field(1, ge=0, le=2, description="OKLCh chroma multiplier at the band center")
    luminance: float = Field(0, ge=-1, le=1, description="Additive OKLab perceptual lightness offset")


class HSL(Controls):
    red: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 29 degrees")
    orange: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 55 degrees")
    yellow: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 105 degrees")
    green: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 145 degrees")
    aqua: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 195 degrees")
    blue: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 264 degrees")
    purple: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 300 degrees")
    magenta: HueBand = Field(default_factory=HueBand, description="OKLCh band centered at 330 degrees")


class CorrectParams(Controls):
    exposure: Exposure = 0
    temperature: Temperature = 0
    tint: Tint = 0
    black_point: BlackPoint = 0
    white_point: WhitePoint = 1

    @model_validator(mode="after")
    def validate_levels(self):
        if self.white_point <= self.black_point:
            raise ValueError("white_point must be greater than black_point")
        return self


class CreativeParams(Controls):
    contrast: Contrast = 1
    saturation: Saturation = 1
    tone_curve: ToneCurve = Field(
        default_factory=lambda: [CurvePoint(x=0, y=0), CurvePoint(x=1, y=1)]
    )
    three_way: ThreeWay = Field(default_factory=ThreeWay)
    hsl: HSL = Field(default_factory=HSL)

    @model_validator(mode="after")
    def validate_curve(self):
        points = self.tone_curve
        if points[0].x != 0 or points[-1].x != 1:
            raise ValueError("tone_curve must start at x=0 and end at x=1")
        if any(a.x >= b.x or a.y > b.y for a, b in zip(points, points[1:])):
            raise ValueError("tone_curve requires strictly increasing x and nondecreasing y")
        return self


class GradeParams(CorrectParams, CreativeParams):
    def staged_dump(self):
        values = self.model_dump()
        return {
            "correct": {key: values[key] for key in CorrectParams.model_fields},
            "grade": {key: values[key] for key in CreativeParams.model_fields},
        }


class StagedParams(Controls):
    correct: CorrectParams = Field(default_factory=CorrectParams)
    grade: CreativeParams = Field(default_factory=CreativeParams)

    def flatten(self):
        return GradeParams.model_validate(self.correct.model_dump() | self.grade.model_dump())


class CorrectPatch(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    exposure: Exposure
    temperature: Temperature
    tint: Tint
    black_point: BlackPoint
    white_point: WhitePoint


class CreativePatch(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    contrast: Contrast
    tone_curve: ToneCurve
    three_way: ThreeWay
    hsl: HSL
    saturation: Saturation


class GradePatch(CorrectPatch, CreativePatch, total=False):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    correct: CorrectPatch
    grade: CreativePatch


_PATCH_ADAPTER = TypeAdapter(GradePatch)


def merge_patch(base, changes):
    return base | {
        key: merge_patch(base.get(key, {}), value) if isinstance(value, dict) else value
        for key, value in changes.items()
    }


def patch_grade(params, changes):
    stages = {"correct", "grade"}
    if stages.intersection(changes) and changes.keys() - stages:
        raise ValueError("Use either flat params or correct/grade stage params in one patch")
    patch = _PATCH_ADAPTER.dump_python(_PATCH_ADAPTER.validate_python(changes), exclude_unset=True)
    if stages.intersection(patch):
        patch = patch.get("correct", {}) | patch.get("grade", {})
    return GradeParams.model_validate(merge_patch(params.model_dump(), patch))


class Region(Controls):
    x: float = Field(ge=0, lt=1)
    y: float = Field(ge=0, lt=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("region must fit inside the normalized image")
        return self


OutputProfile = Literal["sRGB", "Adobe RGB (1998)"]
PreviewSize = Annotated[int, Field(strict=True, ge=64, le=1600)]
