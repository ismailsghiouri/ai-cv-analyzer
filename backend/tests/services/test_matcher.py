import re
import zlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from app.models.skill import Skill, SkillCategory, SkillExtractionResult
from app.services.matcher import (
    MAX_CHUNK_WORDS,
    FloatArray,
    Matcher,
    TextEmbedder,
    chunk_text,
    extract_cv_experience,
    extract_job_missions,
    get_matcher,
)
from app.services.skill_extractor import fold, get_skill_extractor

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"

_WORD_RE = re.compile(r"\w+")


class BagOfWordsEmbedder:
    """Deterministic stand-in for the model: hashed word counts, L2-normalized.

    Identical texts get similarity 1, texts without a common word get 0.
    """

    dim = 4096

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> FloatArray:
        self.calls.append(list(texts))
        vectors = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in _WORD_RE.findall(fold(text)):
                vectors[row, zlib.crc32(word.encode()) % self.dim] += 1
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return (vectors / np.where(norms == 0, 1, norms)).astype(np.float32)


class OppositeEmbedder:
    """Texts mentioning "alpha" point one way, all others the opposite way."""

    def embed(self, texts: Sequence[str]) -> FloatArray:
        return np.array([[1.0, 0.0] if "alpha" in t else [-1.0, 0.0] for t in texts], np.float32)


def _matcher(embedder: TextEmbedder | None = None) -> Matcher:
    return Matcher(embedder or BagOfWordsEmbedder(), get_skill_extractor())


@pytest.fixture(scope="module")
def cv_text() -> str:
    return (FIXTURES_DIR / "sample_cv.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def job_offer_text() -> str:
    return (FIXTURES_DIR / "sample_job_offer.txt").read_text(encoding="utf-8")


# --- Sections -----------------------------------------------------------------


def test_cv_experience_section(cv_text: str) -> None:
    experience = extract_cv_experience(cv_text)

    assert experience is not None
    assert experience.startswith("2022 - aujourd'hui : Développeuse back-end senior")
    assert "tâches asynchrones." in experience
    assert "Master Informatique" not in experience  # "Formation" ends the section
    assert "Langages :" not in experience  # skills come before the section


def test_job_missions_section(job_offer_text: str) -> None:
    missions = extract_job_missions(job_offer_text)

    assert missions is not None
    assert missions.startswith("- Concevoir et développer des APIs REST")
    assert "revue de code" in missions
    assert "Stack technique" not in missions
    assert "Fintech" not in missions


@pytest.mark.parametrize(
    "heading",
    [
        pytest.param("EXPÉRIENCES PROFESSIONNELLES", id="uppercase"),
        pytest.param("Expérience :", id="trailing-colon"),
        pytest.param("  Work   Experience  ", id="english-extra-spaces"),
    ],
)
def test_heading_variants(heading: str) -> None:
    text = f"Jean Dupont\n{heading}\nDéveloppeur chez Acme\nFormation\nMaster"

    assert extract_cv_experience(text) == "Développeur chez Acme"


@pytest.mark.parametrize(
    "heading",
    [
        pytest.param("Vos missions :", id="french"),
        pytest.param("RESPONSABILITÉS", id="uppercase-accented"),
        pytest.param("What you\N{RIGHT SINGLE QUOTATION MARK}ll do", id="curly-apostrophe"),
    ],
)
def test_missions_heading_variants(heading: str) -> None:
    text = f"{heading}\nCoder des APIs\nQui sommes-nous ?\nUne fintech"

    assert extract_job_missions(text) == "Coder des APIs"


def test_heading_with_inline_content_is_not_a_heading() -> None:
    assert extract_job_missions("Missions : développer des APIs\nProfil\nSenior") is None


def test_several_matching_sections_are_joined() -> None:
    text = "Expérience\nPoste A\nFormation\nMaster\nExpériences\nPoste B"

    assert extract_cv_experience(text) == "Poste A\nPoste B"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Développeur Python\nFormation\nMaster", id="no-heading"),
        pytest.param("Expérience\n\nFormation\nMaster", id="empty-section"),
        pytest.param("", id="empty-text"),
    ],
)
def test_missing_section_returns_none(text: str) -> None:
    assert extract_cv_experience(text) is None


# --- Chunking -----------------------------------------------------------------


def test_chunk_text_keeps_short_text_whole() -> None:
    assert chunk_text("Python et\nDocker") == ["Python et Docker"]


def test_chunk_text_does_not_split_lines_that_fit() -> None:
    assert chunk_text("a b c\nd e\nf g h", max_words=5) == ["a b c d e", "f g h"]


def test_chunk_text_splits_long_lines() -> None:
    assert chunk_text("a b c d e f g", max_words=3) == ["a b c", "d e f", "g"]


@pytest.mark.parametrize("text", ["", "  \n\n "])
def test_chunk_text_of_blank_text_is_empty(text: str) -> None:
    assert chunk_text(text) == []


# --- Scoring ------------------------------------------------------------------


def test_identical_texts_score_100() -> None:
    text = "Développer des APIs en Python avec Docker"

    result = _matcher().match(text, text)

    assert result.score == 100
    assert result.breakdown.skills_coverage.score == 100
    assert result.breakdown.semantic_similarity.score == 100
    assert result.breakdown.section_similarity.score == 100


def test_skills_coverage_and_skill_lists() -> None:
    cv = "Python, Docker, Docker, Excel"
    offer = "Python, Python, Docker, Kubernetes, Kafka"

    result = _matcher().match(cv, offer)

    assert result.breakdown.skills_coverage.score == 50
    assert result.matched_skills == [
        Skill(name="Python", category=SkillCategory.PROGRAMMING_LANGUAGES, occurrences=2),
        Skill(name="Docker", category=SkillCategory.DEVOPS, occurrences=1),
    ]  # job offer occurrences, most frequent first
    assert result.missing_skills == [
        Skill(name="Apache Kafka", category=SkillCategory.DATA, occurrences=1),
        Skill(name="Kubernetes", category=SkillCategory.DEVOPS, occurrences=1),
    ]


def test_pre_extracted_skills_are_used_instead_of_extracting_again() -> None:
    python = Skill(name="Python", category=SkillCategory.PROGRAMMING_LANGUAGES, occurrences=1)
    rust = Skill(name="Rust", category=SkillCategory.PROGRAMMING_LANGUAGES, occurrences=1)
    skills = SkillExtractionResult(cv_skills=[python], job_offer_skills=[python, rust])

    # The texts mention no skill: only the given skills can produce these lists.
    result = _matcher().match("texte du CV", "texte de l'offre", skills=skills)

    assert result.matched_skills == [python]
    assert result.missing_skills == [rust]
    assert result.breakdown.skills_coverage.score == 50


def test_global_score_is_the_weighted_sum_of_sub_scores(cv_text: str, job_offer_text: str) -> None:
    result = _matcher().match(cv_text, job_offer_text)

    parts = result.breakdown
    assert (parts.skills_coverage.weight, parts.semantic_similarity.weight) == (0.5, 0.3)
    assert parts.section_similarity.weight == 0.2
    weighted = sum(
        part.weight * part.score
        for part in (parts.skills_coverage, parts.semantic_similarity, parts.section_similarity)
    )
    # Sub-scores are rounded for display, the global score is computed before rounding.
    assert abs(result.score - weighted) <= 1
    assert 0 < result.score < 100


def test_coverage_weight_is_redistributed_when_offer_has_no_skill() -> None:
    result = _matcher().match("Boulanger depuis dix ans", "Recherche boulanger motivé")

    parts = result.breakdown
    assert result.matched_skills == result.missing_skills == []
    assert parts.skills_coverage.weight == 0
    assert parts.semantic_similarity.weight == pytest.approx(0.6)
    assert parts.section_similarity.weight == pytest.approx(0.4)
    assert result.score == parts.semantic_similarity.score  # no sections: same texts


def test_unrelated_texts_score_0() -> None:
    result = _matcher().match("Python et Docker", "Kubernetes, Kafka")

    assert result.score == 0
    assert result.breakdown.semantic_similarity.score == 0


def test_empty_cv_scores_0() -> None:
    result = _matcher().match("", "Développeur Python")

    assert result.score == 0
    assert [skill.name for skill in result.missing_skills] == ["Python"]


def test_negative_similarity_counts_as_0() -> None:
    result = _matcher(OppositeEmbedder()).match("alpha", "beta")

    assert result.breakdown.semantic_similarity.score == 0
    assert result.breakdown.section_similarity.score == 0


def test_section_similarity_compares_experience_with_missions() -> None:
    cv = "Profil\nPassionnée de cuisine\nExpérience\nDéploiement Kubernetes"
    offer = "Qui sommes-nous ?\nUn restaurant\nVos missions\nDéploiement Kubernetes"

    result = _matcher().match(cv, offer)

    section = result.breakdown.section_similarity
    assert section.cv_experience_found and section.job_missions_found
    assert section.score == 100
    assert result.breakdown.semantic_similarity.score < 100


def test_section_similarity_falls_back_to_whole_text() -> None:
    cv = "Déploiement Kubernetes"
    offer = "Vos missions\nDéploiement Kubernetes\nProfil\nSenior"

    section = _matcher().match(cv, offer).breakdown.section_similarity

    assert not section.cv_experience_found
    assert section.job_missions_found
    assert section.score == 100  # whole CV vs missions


def test_embeddings_are_computed_in_one_batch_of_bounded_chunks() -> None:
    embedder = BagOfWordsEmbedder()
    long_cv = "Expérience\n" + " ".join(["Python"] * (3 * MAX_CHUNK_WORDS))

    _matcher(embedder).match(long_cv, "Vos missions\nPython")

    assert len(embedder.calls) == 1
    assert all(len(chunk.split()) <= MAX_CHUNK_WORDS for chunk in embedder.calls[0])


# --- Real model (only when cached locally, see conftest) ----------------------


@pytest.fixture(scope="module")
def real_matcher() -> Matcher:
    try:
        return get_matcher()
    except OSError as exc:  # model not in the local Hugging Face cache
        pytest.skip(f"Embedding model unavailable offline: {exc}")


def test_matcher_is_built_once(real_matcher: Matcher) -> None:
    assert get_matcher() is real_matcher


def test_real_model_on_realistic_cv(
    real_matcher: Matcher, cv_text: str, job_offer_text: str
) -> None:
    bakery_offer = (
        "Boulangerie artisanale recherche un boulanger (H/F).\n"
        "Vos missions\n"
        "Pétrir et façonner le pain, préparer les viennoiseries, gérer la cuisson au four "
        "et accueillir les clients en boutique le week-end."
    )

    result = real_matcher.match(cv_text, job_offer_text)
    unrelated = real_matcher.match(cv_text, bakery_offer)

    missing = {skill.name for skill in result.missing_skills}
    assert {"Kubernetes", "Apache Kafka", "GitHub Actions"} <= missing
    assert result.breakdown.section_similarity.cv_experience_found
    assert result.breakdown.section_similarity.job_missions_found
    assert (
        result.breakdown.semantic_similarity.score > unrelated.breakdown.semantic_similarity.score
    )
    assert result.breakdown.section_similarity.score > unrelated.breakdown.section_similarity.score
    assert result.score > unrelated.score
