"""Match score between a CV and a job offer.

The score (0-100) is a weighted sum of three components:

- **Skills coverage** (50%): share of the job offer skills that also appear in the CV.
- **Semantic similarity** (30%): cosine similarity between embeddings of the whole CV
  and the whole job offer.
- **Section similarity** (20%): cosine similarity between the CV experience section and
  the job offer missions section. A section whose heading is not found is replaced by
  the whole document.

When the job offer contains no known skill, coverage is undefined: its weight is spread
over the two other components in proportion to their own weights.

Embeddings come from `all-MiniLM-L6-v2`, which truncates its input at 256 word pieces.
Long texts are therefore split into chunks that are embedded separately and averaged,
so that the end of a CV still counts.
"""

import re
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

import numpy as np
from numpy.typing import NDArray
from sentence_transformers import SentenceTransformer

from app.models.match import MatchResult, MatchScoreBreakdown, SectionSubScore, SubScore
from app.models.skill import Skill, SkillExtractionResult
from app.services.skill_extractor import SkillExtractor, fold, get_skill_extractor

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

SKILLS_COVERAGE_WEIGHT = 0.5
SEMANTIC_SIMILARITY_WEIGHT = 0.3
SECTION_SIMILARITY_WEIGHT = 0.2

# About 120 words stay under the model's 256 word-piece limit, French text included.
MAX_CHUNK_WORDS = 120

FloatArray = NDArray[np.float32]


class TextEmbedder(Protocol):
    """Turns texts into embeddings."""

    def embed(self, texts: Sequence[str]) -> FloatArray:
        """Return one L2-normalized row per text, shape `(len(texts), dim)`."""
        ...


class SentenceTransformerEmbedder:
    """`TextEmbedder` backed by a sentence-transformers model. Loading it is slow: reuse it."""

    def __init__(self, model_name: str = EMBEDDING_MODEL_NAME) -> None:
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: Sequence[str]) -> FloatArray:
        vectors = self._model.encode(list(texts), normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vectors, dtype=np.float32)


# --- Sections -----------------------------------------------------------------

# Headings are compared after `_normalize_heading`: folded, without trailing colon.
_CV_EXPERIENCE_HEADINGS = frozenset(
    {
        "experience", "experiences", "experience professionnelle",
        "experiences professionnelles", "parcours professionnel", "parcours",
        "emplois", "work experience", "professional experience", "employment history",
        "employment", "work history",
    }
)  # fmt: skip
_JOB_MISSIONS_HEADINGS = frozenset(
    {
        "missions", "mission", "vos missions", "votre mission", "les missions",
        "missions principales", "vos principales missions", "responsabilites",
        "vos responsabilites", "description du poste", "le poste", "votre role",
        "ce que vous ferez", "au quotidien", "responsibilities", "your role",
        "your mission", "what you will do", "what you'll do", "job description",
        "the role",
    }
)  # fmt: skip
# Other headings: they only mark where the previous section ends.
_OTHER_HEADINGS = frozenset(
    {
        "profil", "profil recherche", "votre profil", "le profil", "resume", "a propos",
        "a propos de moi", "competences", "competences techniques", "hard skills",
        "soft skills", "savoir-etre", "stack", "stack technique",
        "environnement technique", "outils", "formation", "formations", "education",
        "diplomes", "certifications", "langues", "projets", "projets personnels",
        "centres d'interet", "loisirs", "interets", "references", "contact",
        "qui sommes-nous", "l'entreprise", "entreprise",
        "avantages", "pourquoi nous rejoindre", "processus de recrutement",
        "methodologie", "informations complementaires", "summary", "profile", "about",
        "about us", "skills", "technical skills", "languages", "projects", "interests",
        "hobbies", "requirements", "qualifications", "benefits", "who we are",
    }
)  # fmt: skip
_ALL_HEADINGS = _CV_EXPERIENCE_HEADINGS | _JOB_MISSIONS_HEADINGS | _OTHER_HEADINGS

_HEADING_TRAILING_RE = re.compile(r"[\s:?]+$")
_WHITESPACE_RE = re.compile(r"\s+")
_APOSTROPHES = str.maketrans({0x2018: "'", 0x2019: "'", 0x02BC: "'"})


def _normalize_heading(line: str) -> str:
    folded = fold(line.translate(_APOSTROPHES))
    return _HEADING_TRAILING_RE.sub("", _WHITESPACE_RE.sub(" ", folded).strip())


def extract_section(text: str, headings: frozenset[str]) -> str | None:
    """Return the text under the given headings, or `None` if there is none.

    A heading is a line made only of a known heading (trailing colon or question
    mark aside). A section runs until the next known heading. Several matching sections
    are joined.
    """
    sections: list[str] = []
    current: list[str] | None = None
    for line in text.splitlines():
        heading = _normalize_heading(line)
        if heading in _ALL_HEADINGS:
            if current:
                sections.append("\n".join(current))
            current = [] if heading in headings else None
        elif current is not None and line.strip():
            current.append(line.strip())
    if current:
        sections.append("\n".join(current))
    return "\n".join(sections) or None


def extract_cv_experience(cv_text: str) -> str | None:
    """Return the experience section of a CV, if a heading for it is found."""
    return extract_section(cv_text, _CV_EXPERIENCE_HEADINGS)


def extract_job_missions(job_offer_text: str) -> str | None:
    """Return the missions section of a job offer, if a heading for it is found."""
    return extract_section(job_offer_text, _JOB_MISSIONS_HEADINGS)


# --- Embeddings ---------------------------------------------------------------


def chunk_text(text: str, max_words: int = MAX_CHUNK_WORDS) -> list[str]:
    """Split `text` into chunks of at most `max_words` words, keeping lines together."""
    chunks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        words = line.split()
        if current and len(current) + len(words) > max_words:
            chunks.append(" ".join(current))
            current = []
        while len(words) > max_words:
            chunks.append(" ".join(words[:max_words]))
            words = words[max_words:]
        current.extend(words)
    if current:
        chunks.append(" ".join(current))
    return chunks


def _cosine_similarities(embedder: TextEmbedder, pairs: Sequence[tuple[str, str]]) -> list[float]:
    """Cosine similarity of each pair of texts, embedding every chunk in a single batch.

    A document embedding is the normalized mean of its chunk embeddings. An empty text
    has similarity 0 with anything.
    """
    documents = [document for pair in pairs for document in pair]
    chunked = [chunk_text(document) for document in documents]
    all_chunks = [chunk for chunks in chunked for chunk in chunks]
    vectors = embedder.embed(all_chunks) if all_chunks else np.empty((0, 0), np.float32)

    embeddings: list[FloatArray | None] = []
    start = 0
    for chunks in chunked:
        if not chunks:
            embeddings.append(None)
            continue
        mean = vectors[start : start + len(chunks)].mean(axis=0)
        start += len(chunks)
        norm = float(np.linalg.norm(mean))
        embeddings.append(mean / norm if norm else None)

    similarities: list[float] = []
    for left, right in zip(embeddings[::2], embeddings[1::2], strict=True):
        similarities.append(0.0 if left is None or right is None else float(left @ right))
    return similarities


def _similarity_to_score(similarity: float) -> float:
    """Map a cosine similarity to 0-100. Negative similarities count as no similarity."""
    return min(max(similarity, 0.0), 1.0) * 100


# --- Matcher ------------------------------------------------------------------


class Matcher:
    """Computes the match score. Build once and reuse: it holds the embedding model."""

    def __init__(self, embedder: TextEmbedder, skill_extractor: SkillExtractor) -> None:
        self._embedder = embedder
        self._skill_extractor = skill_extractor

    def match(
        self,
        cv_text: str,
        job_offer_text: str,
        *,
        skills: SkillExtractionResult | None = None,
    ) -> MatchResult:
        """Score how well `cv_text` matches `job_offer_text`.

        `skills` are the skills already extracted from both texts; they are extracted
        here when not given.
        """
        if skills is None:
            skills = SkillExtractionResult(
                cv_skills=self._skill_extractor.extract(cv_text),
                job_offer_skills=self._skill_extractor.extract(job_offer_text),
            )
        matched_skills, missing_skills = _compare_skills(skills)
        offer_skill_count = len(matched_skills) + len(missing_skills)

        cv_experience = extract_cv_experience(cv_text)
        job_missions = extract_job_missions(job_offer_text)
        semantic, sections = _cosine_similarities(
            self._embedder,
            [
                (cv_text, job_offer_text),
                (cv_experience or cv_text, job_missions or job_offer_text),
            ],
        )

        raw_scores = {
            "coverage": 100 * len(matched_skills) / offer_skill_count if offer_skill_count else 0.0,
            "semantic": _similarity_to_score(semantic),
            "sections": _similarity_to_score(sections),
        }
        weights = _effective_weights(has_offer_skills=offer_skill_count > 0)
        score = sum(weights[name] * raw_scores[name] for name in weights)

        return MatchResult(
            score=round(score),
            breakdown=MatchScoreBreakdown(
                skills_coverage=SubScore(
                    score=round(raw_scores["coverage"]), weight=weights["coverage"]
                ),
                semantic_similarity=SubScore(
                    score=round(raw_scores["semantic"]), weight=weights["semantic"]
                ),
                section_similarity=SectionSubScore(
                    score=round(raw_scores["sections"]),
                    weight=weights["sections"],
                    cv_experience_found=cv_experience is not None,
                    job_missions_found=job_missions is not None,
                ),
            ),
            matched_skills=matched_skills,
            missing_skills=missing_skills,
        )


def _compare_skills(skills: SkillExtractionResult) -> tuple[list[Skill], list[Skill]]:
    """Split the job offer skills into those found in the CV and those missing.

    Skills keep their job offer occurrences and order (most frequent first).
    """
    cv_skill_names = {skill.name for skill in skills.cv_skills}
    offer_skills = skills.job_offer_skills
    matched = [skill for skill in offer_skills if skill.name in cv_skill_names]
    missing = [skill for skill in offer_skills if skill.name not in cv_skill_names]
    return matched, missing


def _effective_weights(*, has_offer_skills: bool) -> dict[str, float]:
    if has_offer_skills:
        return {
            "coverage": SKILLS_COVERAGE_WEIGHT,
            "semantic": SEMANTIC_SIMILARITY_WEIGHT,
            "sections": SECTION_SIMILARITY_WEIGHT,
        }
    remaining = SEMANTIC_SIMILARITY_WEIGHT + SECTION_SIMILARITY_WEIGHT
    return {
        "coverage": 0.0,
        "semantic": SEMANTIC_SIMILARITY_WEIGHT / remaining,
        "sections": SECTION_SIMILARITY_WEIGHT / remaining,
    }


@lru_cache(maxsize=1)
def get_matcher() -> Matcher:
    """Return the shared matcher; the first call loads the embedding model."""
    return Matcher(SentenceTransformerEmbedder(), get_skill_extractor())


def compute_match(cv_text: str, job_offer_text: str) -> MatchResult:
    """Score how well a CV matches a job offer."""
    return get_matcher().match(cv_text, job_offer_text)
