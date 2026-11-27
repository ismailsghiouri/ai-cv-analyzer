"""Schemas for the CV / job offer match score."""

from pydantic import BaseModel, Field

from app.models.skill import Skill


class SubScore(BaseModel):
    """One component of the match score.

    `weight` is the share of the global score this component actually carried. It equals
    the nominal weight unless a component could not be computed and its weight was
    redistributed (see `app.services.matcher`).
    """

    score: int = Field(ge=0, le=100)
    weight: float = Field(ge=0, le=1)


class SectionSubScore(SubScore):
    """Similarity between the CV experience section and the job offer missions.

    When a section heading is not found, the whole text of that document is used instead.
    """

    cv_experience_found: bool
    job_missions_found: bool


class MatchScoreBreakdown(BaseModel):
    """Detail of the three components of the match score."""

    skills_coverage: SubScore
    semantic_similarity: SubScore
    section_similarity: SectionSubScore


class MatchResult(BaseModel):
    """Match between a CV and a job offer."""

    score: int = Field(ge=0, le=100)
    breakdown: MatchScoreBreakdown
    matched_skills: list[Skill] = Field(description="Job offer skills also found in the CV.")
    missing_skills: list[Skill] = Field(description="Job offer skills absent from the CV.")
