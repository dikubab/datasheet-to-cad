"""The part this version understands: a two-row shrouded ("box") pin header.

All dimensions are millimetres. There are no defaults on purpose: every number must
come from the datasheet, or the part is not built.
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

FIELDS = {
    "positions": "Number of pins",
    "pitch": "Pin pitch",
    "length": "Body length",
    "width": "Body width",
    "height": "Body height",
    "wall": "Shroud wall thickness",
    "floor": "Floor thickness",
    "key": "Key slot width",
    "pin": "Pin size (square)",
    "tail": "Solder tail length",
    "mating": "Mating pin length",
}


class HeaderSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    positions: int = Field(ge=4, le=100)
    pitch: float = Field(gt=0, le=10)
    length: float = Field(gt=0, le=200)
    width: float = Field(gt=0, le=50)
    height: float = Field(gt=0, le=50)
    wall: float = Field(gt=0, le=5)
    floor: float = Field(gt=0, le=20)
    key: float = Field(gt=0, le=20)
    pin: float = Field(gt=0, le=3)
    tail: float = Field(gt=0, le=20)
    mating: float = Field(gt=0, le=40)

    @property
    def columns(self) -> int:
        return self.positions // 2

    @model_validator(mode="after")
    def geometry_is_possible(self):
        problems = []
        if self.positions % 2:
            problems.append("an odd number of pins cannot fill two rows")
        if self.pin >= self.pitch:
            problems.append("pins would touch each other")
        if (self.columns - 1) * self.pitch + self.pin > self.length - 2 * self.wall:
            problems.append("pins do not fit inside the body length")
        if self.pitch + self.pin > self.width - 2 * self.wall:
            problems.append("pins do not fit inside the body width")
        if self.floor >= self.height:
            problems.append("floor is thicker than the body height")
        if self.key >= self.length - 2 * self.wall:
            problems.append("key slot is wider than the cavity")
        if self.floor + self.mating > self.height:
            problems.append("pins stick out above the shroud")
        if problems:
            raise ValueError("; ".join(problems))
        return self
