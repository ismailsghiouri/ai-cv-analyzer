from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models.skill import Skill, SkillCategory
from app.services.skill_extractor import (
    SkillExtractor,
    SkillTaxonomy,
    extract_cv_and_offer_skills,
    extract_skills,
    fold,
    get_skill_extractor,
    load_taxonomy,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _counts(text: str) -> dict[str, int]:
    return {skill.name: skill.occurrences for skill in extract_skills(text)}


def _names(text: str) -> set[str]:
    return set(_counts(text))


# --- Taxonomy ----------------------------------------------------------------


def test_bundled_taxonomy_covers_every_category() -> None:
    taxonomy = load_taxonomy()

    assert taxonomy.size >= 300
    assert set(taxonomy.categories) == set(SkillCategory)
    assert all(taxonomy.categories.values())


def test_taxonomy_rejects_form_shared_by_two_skills() -> None:
    with pytest.raises(ValidationError, match="used by both 'JavaScript' and 'JSON'"):
        SkillTaxonomy.model_validate(
            {
                "categories": {
                    "programming_languages": [
                        {"name": "JavaScript", "aliases": ["JS"]},
                        {"name": "JSON", "aliases": ["js"]},
                    ]
                }
            }
        )


def test_taxonomy_rejects_unknown_category() -> None:
    with pytest.raises(ValidationError):
        SkillTaxonomy.model_validate({"categories": {"cooking": [{"name": "Baking"}]}})


def test_extractor_is_built_once() -> None:
    assert get_skill_extractor() is get_skill_extractor()


# --- Matching ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("JS", "JavaScript", id="js"),
        pytest.param("k8s", "Kubernetes", id="k8s"),
        pytest.param("Postgres", "PostgreSQL", id="postgres"),
        pytest.param("Golang", "Go", id="golang"),
        pytest.param("GCP", "Google Cloud Platform", id="gcp"),
        pytest.param("sklearn", "scikit-learn", id="sklearn"),
        pytest.param("teamwork", "Travail en équipe", id="english-soft-skill"),
        pytest.param("English", "Anglais", id="english-language"),
    ],
)
def test_synonyms_are_normalized_to_canonical_name(text: str, expected: str) -> None:
    assert _names(f"Compétences : {text}.") == {expected}


def test_matching_is_case_insensitive_and_counts_occurrences() -> None:
    assert _counts("PYTHON, python et Python") == {"Python": 3}


def test_synonyms_add_up_under_the_canonical_name() -> None:
    assert _counts("Kubernetes, k8s, K8S") == {"Kubernetes": 3}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("esprit d'équipe", id="accented"),
        pytest.param("ESPRIT D'EQUIPE", id="no-accents-upper"),
        pytest.param("esprit d\N{RIGHT SINGLE QUOTATION MARK}équipe", id="curly-apostrophe"),
    ],
)
def test_matching_ignores_accents_and_apostrophe_style(text: str) -> None:
    assert _names(text) == {"Travail en équipe"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Expert en Go", {"Go"}, id="go-language"),
        pytest.param("Let's go to production", set(), id="go-verb"),
        pytest.param("Front avec Vue et Nuxt", {"Vue.js", "Nuxt"}, id="vue-framework"),
        pytest.param("Une vue d'ensemble", set(), id="vue-noun"),
        pytest.param("Design d'APIs REST", {"API REST"}, id="rest-api"),
        pytest.param("The rest of the team", set(), id="rest-word"),
        pytest.param("Jobs Spark sur Databricks", {"Apache Spark", "Databricks"}, id="spark"),
    ],
)
def test_ambiguous_names_only_match_with_exact_case(text: str, expected: set[str]) -> None:
    assert _names(text) == expected


def test_longest_overlapping_match_wins() -> None:
    assert _names("Apps en React Native, API en Spring Boot") == {"React Native", "Spring Boot"}


def test_skills_are_not_matched_inside_other_words() -> None:
    assert _names("JavaScript, Node.js, PostgreSQL") == {"JavaScript", "Node.js", "PostgreSQL"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("C/C++/C#", {"C", "C++", "C#"}, id="slash-separated-symbols"),
        pytest.param("CI/CD", {"CI/CD"}, id="ci-cd"),
        pytest.param("Python/Django", {"Python", "Django"}, id="slash-separated-words"),
        pytest.param("Statistiques en R.", {"Statistiques", "R"}, id="single-letter-then-period"),
        pytest.param("d'AWS et de l'IA", {"AWS", "Intelligence artificielle"}, id="elision"),
        pytest.param(".NET Core, ASP.NET", {".NET", "ASP.NET"}, id="dotnet"),
        pytest.param("front-end, front end", {"Développement front-end"}, id="hyphen-or-space"),
        pytest.param("Objective-C", {"Objective-C"}, id="hyphenated-name"),
    ],
)
def test_tech_names_with_punctuation(text: str, expected: set[str]) -> None:
    assert _names(text) == expected


def test_skills_have_category_and_are_sorted_by_frequency_then_name() -> None:
    skills = extract_skills("Docker, AWS, Python, Docker, Python, Docker, agile")

    assert skills == [
        Skill(name="Docker", category=SkillCategory.DEVOPS, occurrences=3),
        Skill(name="Python", category=SkillCategory.PROGRAMMING_LANGUAGES, occurrences=2),
        Skill(name="Agile", category=SkillCategory.METHODOLOGIES, occurrences=1),
        Skill(name="AWS", category=SkillCategory.CLOUD, occurrences=1),
    ]


@pytest.mark.parametrize("text", ["", "   \n ", "Bonjour, je cherche un poste."])
def test_text_without_skills_returns_empty_list(text: str) -> None:
    assert extract_skills(text) == []


def test_custom_taxonomy() -> None:
    taxonomy = SkillTaxonomy.model_validate(
        {"categories": {"tools": [{"name": "Excalidraw", "aliases": ["excali"]}]}}
    )

    skills = SkillExtractor(taxonomy).extract("Schémas sur Excali et excalidraw")

    assert skills == [Skill(name="Excalidraw", category=SkillCategory.TOOLS, occurrences=2)]


def test_fold() -> None:
    assert fold("Équipe ÇA Naïve") == "equipe ca naive"


# --- Realistic CV and job offer ---------------------------------------------


@pytest.fixture(scope="module")
def cv_text() -> str:
    return (FIXTURES_DIR / "sample_cv.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def job_offer_text() -> str:
    return (FIXTURES_DIR / "sample_job_offer.txt").read_text(encoding="utf-8")


def test_realistic_cv_and_job_offer(cv_text: str, job_offer_text: str) -> None:
    result = extract_cv_and_offer_skills(cv_text, job_offer_text)

    cv = {skill.name: skill for skill in result.cv_skills}
    offer = {skill.name: skill for skill in result.job_offer_skills}

    assert {
        "Python", "Django", "Django REST Framework", "FastAPI", "Flask", "Pydantic", "Celery",
        "PostgreSQL", "Redis", "MongoDB", "AWS", "Amazon EC2", "Amazon S3", "Docker",
        "Docker Compose", "GitLab CI", "Terraform", "Linux", "CI/CD", "Pandas",
        "Apache Airflow", "ETL", "Git", "Jira", "Confluence", "pytest", "Tests unitaires",
        "Microservices", "Agile", "Scrum", "Revue de code", "Rigueur", "Autonomie",
        "Écoute active", "Travail en équipe", "Mentorat", "Anglais", "Espagnol",
    } <= cv.keys()  # fmt: skip
    assert cv["Python"].occurrences == 4
    assert cv["PostgreSQL"].occurrences == 3
    assert cv["Apache Airflow"].occurrences == 2  # "Apache Airflow" + "Airflow"

    assert {
        "Python", "FastAPI", "PostgreSQL", "Redis", "Apache Kafka", "Docker", "Kubernetes",
        "AWS", "Terraform", "GitHub Actions", "CI/CD", "Infrastructure as Code",
        "Prometheus", "Grafana", "Observabilité", "Architecture événementielle", "Go",
        "OWASP", "Tests unitaires", "Tests d'intégration", "Revue de code", "Agile",
        "Scrum", "Pair programming", "Microservices", "Travail en équipe", "Autonomie",
        "Rigueur", "Adaptabilité", "Communication écrite", "Anglais",
    } <= offer.keys()  # fmt: skip
    assert offer["Kubernetes"].occurrences == 4  # 3 x "Kubernetes" + "k8s"
    assert offer["Kubernetes"].category is SkillCategory.DEVOPS
    assert offer["Communication écrite"].category is SkillCategory.SOFT_SKILLS

    missing = offer.keys() - cv.keys()
    assert {"Kubernetes", "Apache Kafka", "GitHub Actions", "Go", "Prometheus"} <= missing
    assert not {"Python", "FastAPI", "PostgreSQL", "Docker", "Terraform"} & missing


def test_realistic_texts_have_no_false_positives(cv_text: str, job_offer_text: str) -> None:
    # Words in these texts that are also (parts of) skill names in other contexts.
    false_positives = {"C", "R", "Go", "Lean", "Spring", "Vue.js", "Notion", "Java"}

    assert not false_positives & _names(cv_text)
    assert not (false_positives - {"Go"}) & _names(job_offer_text)
