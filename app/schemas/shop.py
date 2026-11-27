from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ShopStatusRead(BaseModel):
    accepting_orders: bool
    message: Optional[str] = None       # only while paused
    reopens_at: Optional[datetime] = None


class ShopStatusUpdate(BaseModel):
    accepting_orders: bool
    pause_minutes: Optional[int] = Field(default=None, ge=1, le=720)   # empty = until reopened
    message: Optional[str] = Field(default=None, max_length=140)