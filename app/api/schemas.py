from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl


ShortCode = Annotated[str, Field(min_length=4, max_length=32)]


class CreateShortUrlRequest(BaseModel):
    url: HttpUrl = Field(alias="target_url")
    custom_code: ShortCode | None = None
    expires_in_seconds: int | None = Field(default=None, ge=60)

    model_config = {
        "populate_by_name": True,
    }


class ShortUrlResponse(BaseModel):
    short_code: ShortCode
    original_url: HttpUrl
    short_url: HttpUrl
    created_at: datetime
    expires_at: datetime | None = None
    hit_count: int = 0


class ResolveResponse(BaseModel):
    original_url: HttpUrl
    short_code: ShortCode
