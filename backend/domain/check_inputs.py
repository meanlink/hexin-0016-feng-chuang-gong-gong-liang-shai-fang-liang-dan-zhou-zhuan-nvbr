from typing import Annotated

from pydantic import AwareDatetime, Field, StringConstraints

from domain.vocabulary import Code, Input


class EventTime(Input):
    at: AwareDatetime


class MoistureReading(EventTime):
    moisture_pct: Annotated[int, Field(ge=0, le=100)]


class Extension(Input):
    minutes: Annotated[int, Field(ge=15, le=180)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=240)]


class Collect(EventTime):
    claim_tag: Code


class Unhang(EventTime):
    pass
