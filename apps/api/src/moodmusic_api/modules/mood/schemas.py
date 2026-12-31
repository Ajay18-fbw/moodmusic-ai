from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

MAX_NOTE_LENGTH = 500


class MoodLabel(StrEnum):
    CALM = "calm"
    CONTENT = "content"
    HAPPY = "happy"
    EXCITED = "excited"
    TENSE = "tense"
    STRESSED = "stressed"
    SAD = "sad"
    TIRED = "tired"
    BORED = "bored"
    FOCUSED = "focused"
    RESTLESS = "restless"
    NEUTRAL = "neutral"


class Goal(StrEnum):
    FOCUS = "focus"
    RELAX = "relax"
    ENERGISE = "energise"
    UPLIFT = "uplift"
    WIND_DOWN = "wind_down"
    MATCH_MOOD = "match_mood"
    EXPLORE = "explore"


class Activity(StrEnum):
    WORKING = "working"
    STUDYING = "studying"
    COMMUTING = "commuting"
    EXERCISING = "exercising"
    RELAXING = "relaxing"
    SOCIALISING = "socialising"
    OTHER = "other"


def _without_repeats(labels: list[MoodLabel]) -> list[MoodLabel]:
    return list(dict.fromkeys(labels))


Coordinate = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
Scale = Annotated[int, Field(ge=1, le=5)]
Labels = Annotated[
    list[MoodLabel], Field(max_length=len(MoodLabel)), AfterValidator(_without_repeats)
]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_LENGTH)]


class Desired(BaseModel):
    """What the user wants: a goal, a point on the Mood Field, or both."""

    model_config = ConfigDict(extra="forbid")

    goal: Goal | None = None
    valence: Coordinate | None = None
    arousal: Coordinate | None = None

    @model_validator(mode="after")
    def _whole_point(self) -> Self:
        if (self.valence is None) != (self.arousal is None):
            raise ValueError("send both valence and arousal, or neither")
        return self


class CheckinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valence: Annotated[Coordinate, Field(description="Unpleasant (-1) to pleasant (1)")]
    arousal: Annotated[Coordinate, Field(description="Calm (-1) to full of energy (1)")]
    energy: Scale | None = None
    stress: Scale | None = None
    focus: Scale | None = None
    labels: Labels = []
    note: Annotated[Note | None, Field(description="Stored encrypted")] = None
    desired: Desired | None = None
    activity: Activity | None = None


class CheckinChange(BaseModel):
    """Only the fields that are sent change. Null clears a field, where it can be empty."""

    model_config = ConfigDict(extra="forbid")

    valence: Coordinate = 0
    arousal: Coordinate = 0
    energy: Scale | None = None
    stress: Scale | None = None
    focus: Scale | None = None
    labels: Labels = []
    note: Note | None = None
    desired: Desired | None = None
    activity: Activity | None = None


class Checkin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    valence: float
    arousal: float
    energy: int | None
    stress: int | None
    focus: int | None
    labels: list[MoodLabel]
    note: str | None
    is_note_unreadable: Annotated[
        bool, Field(description="There is a note, but the key it was encrypted with is gone")
    ]
    desired: Desired
    activity: Activity | None


class CheckinsResponse(BaseModel):
    items: list[Checkin]
    next_cursor: str | None


class CheckinOptions(BaseModel):
    can_save_notes: Annotated[
        bool, Field(description="False if the server has no key to encrypt notes with")
    ]


def stored_values(body: CheckinRequest | CheckinChange) -> dict[str, Any]:
    """Column values of the fields that were sent, except the note."""
    sent = body.model_dump(exclude_unset=True, exclude={"note", "desired"})
    if "desired" in body.model_fields_set:
        desired = body.desired or Desired()
        sent |= {f"desired_{name}": value for name, value in desired.model_dump().items()}
    return sent
