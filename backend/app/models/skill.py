"""Schemas for skills detected in a CV or a job offer."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class SkillCategory(StrEnum):
    """Stable category identifiers; the frontend maps them to French labels."""

    PROGRAMMING_LANGUAGES = "programming_languages"
    FRONTEND = "frontend"
    BACKEND = "backend"
    MOBILE = "mobile"
    DATABASES = "databases"
    CLOUD = "cloud"
    DEVOPS = "devops"
    DATA = "data"
    AI_ML = "ai_ml"
    TESTING = "testing"
    TOOLS = "tools"
    METHODOLOGIES = "methodologies"
    PROJECT_MANAGEMENT = "project_management"
    SECURITY = "security"
    SOFT_SKILLS = "soft_skills"
    SPOKEN_LANGUAGES = "spoken_languages"


class Skill(BaseModel):
    """A skill found in a text, under its canonical taxonomy name."""

    model_config = ConfigDict(frozen=True)

    name: str
    category: SkillCategory
    occurrences: int = Field(ge=1)


class SkillExtractionResult(BaseModel):
    """Skills extracted from both sides of an analysis."""

    cv_skills: list[Skill]
    job_offer_skills: list[Skill]
