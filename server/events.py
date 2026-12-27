"""The one event format that every computer must use.

Each event type lists exactly which details it may carry. Anything else is refused,
so passwords, typed text or file contents can't be stored by accident.
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from pydantic import (
    BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError, field_validator, model_validator,
)

from .config import MAX_FUTURE_HOURS

Name = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f]+$")]
FilePath = Annotated[str, Field(min_length=1, max_length=500, pattern=r"^[^\x00-\x1f]+$")]
Bytes = Annotated[StrictInt, Field(ge=0, le=10**15)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoDetails(Strict):
    pass


class FileOpened(Strict):
    path: FilePath
    sensitive: StrictBool


class UsbConnected(Strict):
    device_id: Name
    device_name: Name


class UsbCopy(Strict):
    device_id: Name
    path: FilePath
    size_bytes: Bytes
    sensitive: StrictBool | None = None   # Optional: older computers don't send it


class ProgramStarted(Strict):
    program: Name


class NetworkUsage(Strict):
    bytes_sent: Bytes
    outside_bytes: Bytes | None = None    # Optional: how much of it left for sites that aren't the company's

    @model_validator(mode="after")
    def part_of_all(self):
        if self.outside_bytes is not None and self.outside_bytes > self.bytes_sent:
            raise ValueError("outside_bytes can't be more than bytes_sent")
        return self


DETAILS_BY_TYPE: dict[str, type[Strict]] = {
    "login": NoDetails,
    "login_failed": NoDetails,
    "logout": NoDetails,
    "file_opened": FileOpened,
    "usb_connected": UsbConnected,
    "usb_copy": UsbCopy,
    "program_started": ProgramStarted,
    "network_usage": NetworkUsage,
}


class Event(Strict):
    event_id: Name
    computer: Name
    user: Name
    time: str
    type: str
    details: dict[str, Any] = {}

    @field_validator("time")
    @classmethod
    def to_utc(cls, value: str) -> str:
        """Store every time in UTC and in one format, so text order is time order."""
        try:
            moment = datetime.fromisoformat(value)
            if moment.tzinfo is None:
                raise ValueError
            moment = moment.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise ValueError("must be a date and time with a time zone, like 2026-12-25T02:14:00Z")
        if moment > datetime.now(timezone.utc) + timedelta(hours=MAX_FUTURE_HOURS):
            raise ValueError("is too far in the future; check the computer's clock")
        return moment.isoformat(timespec="microseconds")

    @field_validator("type")
    @classmethod
    def known_type(cls, value: str) -> str:
        if value not in DETAILS_BY_TYPE:
            raise ValueError("unknown event type")
        return value


def _describe(error: ValidationError, prefix: str = "") -> str:
    """Say what is wrong without repeating the bad value, which may be private."""
    first = error.errors(include_url=False, include_input=False, include_context=False)[0]
    where = prefix + ".".join(str(part) for part in first["loc"])
    text = f"{where or 'event'}: {first['msg']}"
    return text.encode("utf-8", "replace").decode()[:200]


def check_event(raw: Any, sender: str) -> tuple[Event | None, str | None]:
    """Return (event, None) if it's valid, or (None, reason) if it isn't."""
    try:
        event = Event.model_validate(raw)
    except ValidationError as error:
        return None, _describe(error)
    if event.computer != sender:
        return None, "computer: doesn't match the key used to send it"
    try:
        details = DETAILS_BY_TYPE[event.type].model_validate(event.details)
    except ValidationError as error:
        return None, _describe(error, "details.")
    event.details = details.model_dump(exclude_none=True)
    return event, None
