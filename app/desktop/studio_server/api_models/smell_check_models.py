from datetime import date

from kiln_server.smell_checks import SmellCheckLimit, SmellDetection
from pydantic import BaseModel, Field


class SmellCheckModel(BaseModel):
    model_name: str
    model_provider_name: str
    display_name: str
    release_date: date | None
    release_date_estimated: bool


class SmellCheckResponse(BaseModel):
    detections: list[SmellDetection] = Field(
        description="Configuration measurements outside the reference limits, in check and attachment order."
    )
    checked: tuple[SmellCheckLimit, ...] = Field(
        description="All supported checks and their limits, including checks with unavailable inputs."
    )
    unread_tools: list[str] = Field(
        description="Attached tool IDs whose definitions could not be read."
    )
    unread_skills: list[str] = Field(
        description="Attached skill tool IDs whose text could not be read."
    )
    model: SmellCheckModel | None = Field(
        description="Selected model and its catalogue release date, when available."
    )
