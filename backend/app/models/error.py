"""Error payload shared by every API error response."""

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """An API error: a stable code for the frontend and a message for the end user."""

    code: str = Field(description="Stable machine-readable identifier, e.g. 'file_too_large'.")
    message: str = Field(description="Explanation in French, ready to show to the end user.")
