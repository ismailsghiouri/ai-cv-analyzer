import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from app.models.match import MatchResult, MatchScoreBreakdown, SectionSubScore, SubScore
from app.models.skill import SkillExtractionResult
from app.services.matcher import FloatArray, Matcher, get_matcher
from app.services.skill_extractor import get_skill_extractor
from eval.eval import (
    CaseResult,
    CaseSpec,
    Tier,
    find_ordering_violations,
    format_table,
    load_cases,
    main,
    tier_margins,
)


def _match(score: int) -> MatchResult:
    return MatchResult(
        score=score,
        breakdown=MatchScoreBreakdown(
            skills_coverage=SubScore(score=score, weight=0.5),
            semantic_similarity=SubScore(score=score, weight=0.3),
            section_similarity=SectionSubScore(
                score=score, weight=0.2, cv_experience_found=True, job_missions_found=True
            ),
        ),
        matched_skills=[],
        missing_skills=[],
    )


def _result(case_id: str, tier: Tier, score: int) -> CaseResult:
    return CaseResult(spec=CaseSpec(id=case_id, tier=tier, description=""), match=_match(score))


class FixedScoreMatcher(Matcher):
    """Scores each case from the first line of its CV, e.g. "score: 80"."""

    def __init__(self) -> None:
        super().__init__(
            embedder=_ZeroEmbedder(),  # never called: `match` is overridden
            skill_extractor=get_skill_extractor(),
        )

    def match(
        self,
        cv_text: str,
        job_offer_text: str,
        *,
        skills: SkillExtractionResult | None = None,
    ) -> MatchResult:
        return _match(int(cv_text.splitlines()[0].removeprefix("score: ")))


class _ZeroEmbedder:
    def embed(self, texts: Sequence[str]) -> FloatArray:
        raise AssertionError("not expected to be called")


def _write_cases(root: Path, cases: list[tuple[str, str, int]]) -> Path:
    manifest = root / "cases.json"
    manifest.write_text(
        json.dumps({"cases": [{"id": i, "tier": t, "description": ""} for i, t, _ in cases]}),
        encoding="utf-8",
    )
    for case_id, _, score in cases:
        case_dir = root / "cases" / case_id
        case_dir.mkdir(parents=True)
        (case_dir / "cv.txt").write_text(f"score: {score}\n", encoding="utf-8")
        (case_dir / "offer.txt").write_text("Offre\n", encoding="utf-8")
    return manifest


# --- Dataset ------------------------------------------------------------------


def test_bundled_dataset_covers_every_tier() -> None:
    cases = load_cases()

    assert len(cases) == 5
    assert {case.spec.tier for case in cases} == set(Tier)
    assert all(case.cv_text.strip() and case.job_offer_text.strip() for case in cases)


def test_load_cases_rejects_duplicate_ids(tmp_path: Path) -> None:
    manifest = _write_cases(tmp_path, [("same", "good", 80)])
    manifest.write_text(
        json.dumps({"cases": [{"id": "same", "tier": "good", "description": ""}] * 2}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate"):
        load_cases(manifest)


def test_load_cases_fails_on_missing_texts(tmp_path: Path) -> None:
    manifest = tmp_path / "cases.json"
    manifest.write_text(
        json.dumps({"cases": [{"id": "ghost", "tier": "poor", "description": ""}]}),
        encoding="utf-8",
    )

    with pytest.raises(FileNotFoundError):
        load_cases(manifest)


# --- Checks -------------------------------------------------------------------


def test_consistent_ranking_has_no_violation() -> None:
    results = [
        _result("good", Tier.GOOD, 80),
        _result("medium", Tier.MEDIUM, 50),
        _result("poor_a", Tier.POOR, 20),
        _result("poor_b", Tier.POOR, 20),  # ties within a tier are fine
    ]

    assert find_ordering_violations(results) == []
    assert tier_margins(results) == {(Tier.GOOD, Tier.MEDIUM): 30, (Tier.MEDIUM, Tier.POOR): 30}


@pytest.mark.parametrize("poor_score", [60, 61, 90])
def test_lower_tier_scoring_as_high_is_a_violation(poor_score: int) -> None:
    good = _result("good", Tier.GOOD, 60)
    poor = _result("poor", Tier.POOR, poor_score)

    violations = find_ordering_violations([poor, good])

    assert len(violations) == 1
    assert violations[0].better is good
    assert violations[0].worse is poor
    assert "good (good, 60) should score above poor" in violations[0].describe()


def test_margins_skip_missing_tiers() -> None:
    results = [_result("good", Tier.GOOD, 70), _result("poor", Tier.POOR, 75)]

    assert tier_margins(results) == {(Tier.GOOD, Tier.POOR): -5}


def test_table_lists_cases_best_tier_first() -> None:
    table = format_table([_result("poor_case", Tier.POOR, 10), _result("good_case", Tier.GOOD, 90)])

    lines = table.splitlines()
    assert lines[0].split(" | ")[0].strip() == "Case"
    assert lines[2].startswith("good_case")
    assert lines[3].startswith("poor_case")


# --- Script -------------------------------------------------------------------


def test_main_passes_on_consistent_scores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = _write_cases(tmp_path, [("a", "good", 80), ("b", "medium", 50), ("c", "poor", 10)])

    assert main(["--cases", str(manifest)], matcher=FixedScoreMatcher()) == 0
    assert "OK: 3 cases" in capsys.readouterr().out


def test_main_fails_on_inverted_scores(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    manifest = _write_cases(tmp_path, [("a", "good", 30), ("b", "poor", 40)])

    assert main(["--cases", str(manifest)], matcher=FixedScoreMatcher()) == 1
    output = capsys.readouterr().out
    assert "FAIL: 1 ordering violation(s)" in output
    assert "a (good, 30) should score above b (poor, 40)" in output


# --- Real model (only when cached locally, see conftest) ----------------------


def test_bundled_cases_are_ranked_consistently_by_real_model() -> None:
    try:
        matcher = get_matcher()
    except OSError as exc:  # model not in the local Hugging Face cache
        pytest.skip(f"Embedding model unavailable offline: {exc}")

    assert main([], matcher=matcher) == 0
