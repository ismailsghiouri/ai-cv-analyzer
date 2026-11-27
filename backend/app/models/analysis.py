"""Schemas for the qualitative analysis written by the LLM."""

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class RecommendationPriority(StrEnum):
    """Stable priority identifiers; the frontend maps them to French labels."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class QuestionCategory(StrEnum):
    """Stable question category identifiers; the frontend maps them to French labels."""

    TECHNICAL = "technical"
    BEHAVIORAL = "behavioral"
    WEAKNESS = "weakness"


class Recommendation(BaseModel):
    """A concrete change to make to one section of the CV."""

    cv_section: str = Field(description="CV section concerned, e.g. 'Experience' or 'Skills'.")
    issue: str = Field(description="What is wrong or missing in that section for this offer.")
    suggestion: str = Field(description="Concrete rewrite or addition, grounded in the CV.")
    priority: RecommendationPriority


class InterviewQuestion(BaseModel):
    """A likely interview question, with advice on how to answer it."""

    category: QuestionCategory
    question: str
    answer_tip: str = Field(description="How the candidate should approach the answer.")


INTERVIEW_QUESTION_COUNT = 8


class LLMAnalysis(BaseModel):
    """Structured output requested from Claude."""

    summary: str = Field(description="Two or three sentences on the fit between CV and offer.")
    strengths: list[str] = Field(min_length=1)
    recommendations: list[Recommendation] = Field(min_length=1)
    interview_questions: list[InterviewQuestion] = Field(
        min_length=INTERVIEW_QUESTION_COUNT, max_length=INTERVIEW_QUESTION_COUNT
    )

    @model_validator(mode="after")
    def _covers_every_question_category(self) -> "LLMAnalysis":
        missing = set(QuestionCategory) - {q.category for q in self.interview_questions}
        if missing:
            names = ", ".join(sorted(missing))
            raise ValueError(f"interview_questions has no question of category: {names}")
        return self
