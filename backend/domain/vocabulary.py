from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Exposure(StrEnum):
    CROSSWIND = "crosswind"
    SHELTERED = "sheltered"


class Textile(StrEnum):
    COTTON = "cotton"
    DENIM = "denim"
    WOOL = "wool"


class SlipState(StrEnum):
    WAITING = "waiting"
    BOOKED = "booked"
    HANGING = "hanging"
    READY = "ready"
    RELEASED = "released"
    WITHDRAWN = "withdrawn"
    UNHUNG = "unhung"


MOISTURE_LIMITS = {Textile.COTTON: 13, Textile.DENIM: 14, Textile.WOOL: 16}
