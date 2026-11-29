from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.entities import WatchStatus
from app.schemas.media import MediaItemResponse
from app.schemas.types import UtcDateTime

# strict=True: JSON numbers only. Without it, true becomes 1.0 and "9" becomes 9.0 (US-05, BR-04).
_RATING = Field(default=None, ge=1, le=10, strict=True)


class UserLibraryCreate(BaseModel):
    """user_id is NOT Present here: it will be retrieved from the token(current_user) in future, not from the client."""
    media_item_id: int
    status: WatchStatus = WatchStatus.PLAN_TO_WATCH
    rating: Optional[int] = _RATING


class UserLibraryUpdate(BaseModel):
    """Partial update. Omitted fields are unchanged. An explicit null rating clears the rating."""
    status: Optional[WatchStatus] = None
    rating: Optional[int] = _RATING

    @field_validator("status")
    @classmethod
    def status_cannot_be_null(cls, value):
        # Only runs when "status" is sent explicitly, because the default is not validated
        if value is None:
            raise ValueError("status cannot be null")
        return value


class UserLibraryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    media_item_id: int
    status: WatchStatus
    rating: Optional[int] = None
    # Minutes logged on the whole title (#413). Time logged on chapters is not part of it.
    playtime_minutes: int = 0
    updated_at: Optional[UtcDateTime] = None
    media_item: MediaItemResponse


class LibraryIdResponse(BaseModel):
    """One row of GET /library/ids: the entry and its title, without the media item (#453)."""

    id: int
    media_item_id: int


class TitlePlaytimeLogResponse(BaseModel):
    """The saved entry and the new total of the whole title (#413)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    library_entry_id: int
    minutes: int
    logged_at: UtcDateTime
    playtime_minutes: int  # total of all entries of the whole title
