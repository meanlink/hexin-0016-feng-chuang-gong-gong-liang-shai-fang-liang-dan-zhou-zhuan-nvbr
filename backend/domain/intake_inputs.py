from typing import Annotated

from pydantic import AwareDatetime, Field

from domain.vocabulary import Code, Exposure, Input, Label, Textile


class RegisterBay(Input):
    bay_code: Code
    location: Label
    exposure: Exposure
    max_weight_g: Annotated[int, Field(ge=500, le=9000)]
    has_mesh: bool


class BayAvailable(Input):
    enabled: bool


class DryingRequest(Input):
    slip_code: Code
    household_label: Label
    claim_tag: Code
    textile: Textile
    weight_g: Annotated[int, Field(ge=250, le=9000)]
    humidity_pct: Annotated[int, Field(ge=20, le=98)]
    intake_at: AwareDatetime
