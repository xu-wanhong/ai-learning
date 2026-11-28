from datetime import datetime
from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    email: str = Field(pattern=r".*@.*")
    age: int | None = Field(default=None, ge=0, le=150)
    city: str | None = None


class UserOut(BaseModel):
    id: int
    name: str
    email: str | None
    age: int | None
    city: str | None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}   # ⭐ 关键