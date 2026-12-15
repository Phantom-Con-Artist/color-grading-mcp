"""The controls shared by the RAW and raster renderers."""

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class GradePatch(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(extra="forbid", allow_inf_nan=False)

    exposure: Exposure
    temperature: Temperature
    tint: Tint
    saturation: Saturation
    tone_curve: ToneCurve


class GradeParams(Controls):
    exposure: Exposure = 0
    temperature: Temperature = 0
    tint: Tint = 0
    saturation: Saturation = 1
    tone_curve: ToneCurve = Field(
        default_factory=lambda: [CurvePoint(x=0, y=0), CurvePoint(x=1, y=1)]
    )

    @model_validator(mode="after")
    def validate_curve(self):
        points = self.tone_curve
        if points[0].x != 0 or points[-1].x != 1:
            raise ValueError("tone_curve must start at x=0 and end at x=1")
        if any(a.x >= b.x or a.y > b.y for a, b in zip(points, points[1:])):
            raise ValueError("tone_curve requires strictly increasing x and nondecreasing y")
        return self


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
