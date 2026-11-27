"""Check that the match score ranks CV / job offer pairs consistently.

Each case in `cases.json` is a CV and a job offer labelled with a tier (`good`, `medium`
or `poor`), stored as `cases/<id>/cv.txt` and `cases/<id>/offer.txt`. The real matcher
scores every case, then the script checks that every case scores strictly higher than
every case of a lower tier (a good match beats a medium one, which beats a poor one).

Run from `backend/`:

    python -m eval.eval

The exit code is 0 when every check passes, 1 otherwise. The first run downloads the
embedding model unless it is already in the local Hugging Face cache.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations, pairwise
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.models.match import MatchResult
from app.services.matcher import Matcher, get_matcher

EVAL_DIR = Path(__file__).resolve().parent
CASES_MANIFEST = EVAL_DIR / "cases.json"


class Tier(StrEnum):
    """Expected quality of a match, from best to worst."""

    GOOD = "good"
    MEDIUM = "medium"
    POOR = "poor"

    @property
    def rank(self) -> int:
        """Higher is better."""
        return {Tier.GOOD: 2, Tier.MEDIUM: 1, Tier.POOR: 0}[self]


class CaseSpec(BaseModel):
    """One entry of `cases.json`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    tier: Tier
    description: str


class CaseManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cases: list[CaseSpec] = Field(min_length=1)


@dataclass(frozen=True)
class EvalCase:
    spec: CaseSpec
    cv_text: str
    job_offer_text: str


@dataclass(frozen=True)
class CaseResult:
    spec: CaseSpec
    match: MatchResult


@dataclass(frozen=True)
class OrderingViolation:
    """A case that did not score strictly above a case of a lower tier."""

    better: CaseResult
    worse: CaseResult

    def describe(self) -> str:
        return (
            f"{self.better.spec.id} ({self.better.spec.tier}, {self.better.match.score}) "
            f"should score above {self.worse.spec.id} "
            f"({self.worse.spec.tier}, {self.worse.match.score})"
        )


def load_cases(manifest_path: Path = CASES_MANIFEST) -> list[EvalCase]:
    """Read the manifest and the CV / job offer texts it points to."""
    manifest = CaseManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))
    ids = [spec.id for spec in manifest.cases]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate case ids in {manifest_path}.")

    cases_dir = manifest_path.parent / "cases"
    return [
        EvalCase(
            spec=spec,
            cv_text=(cases_dir / spec.id / "cv.txt").read_text(encoding="utf-8"),
            job_offer_text=(cases_dir / spec.id / "offer.txt").read_text(encoding="utf-8"),
        )
        for spec in manifest.cases
    ]


def run_cases(cases: Sequence[EvalCase], matcher: Matcher) -> list[CaseResult]:
    return [
        CaseResult(spec=case.spec, match=matcher.match(case.cv_text, case.job_offer_text))
        for case in cases
    ]


def find_ordering_violations(results: Sequence[CaseResult]) -> list[OrderingViolation]:
    """Return every pair where a higher-tier case does not score strictly higher."""
    violations: list[OrderingViolation] = []
    for left, right in combinations(results, 2):
        if left.spec.tier.rank == right.spec.tier.rank:
            continue
        better, worse = (
            (left, right) if left.spec.tier.rank > right.spec.tier.rank else (right, left)
        )
        if better.match.score <= worse.match.score:
            violations.append(OrderingViolation(better=better, worse=worse))
    return violations


def tier_margins(results: Sequence[CaseResult]) -> dict[tuple[Tier, Tier], int]:
    """For each pair of adjacent tiers present, lowest upper-tier score minus highest lower-tier.

    A positive margin means the two tiers are cleanly separated.
    """
    scores: dict[Tier, list[int]] = {}
    for result in results:
        scores.setdefault(result.spec.tier, []).append(result.match.score)
    present = sorted(scores, key=lambda tier: tier.rank, reverse=True)
    return {
        (upper, lower): min(scores[upper]) - max(scores[lower])
        for upper, lower in pairwise(present)
    }


def format_table(results: Sequence[CaseResult]) -> str:
    """Render the results as a plain-text table, best tier first."""
    headers = ("Case", "Tier", "Score", "Coverage", "Semantic", "Sections", "Skills")
    rows = [
        (
            result.spec.id,
            result.spec.tier.value,
            str(result.match.score),
            str(result.match.breakdown.skills_coverage.score),
            str(result.match.breakdown.semantic_similarity.score),
            str(result.match.breakdown.section_similarity.score),
            f"{len(result.match.matched_skills)}/"
            f"{len(result.match.matched_skills) + len(result.match.missing_skills)}",
        )
        for result in sorted(results, key=lambda r: (-r.spec.tier.rank, -r.match.score))
    ]
    widths = [max(len(row[i]) for row in (headers, *rows)) for i in range(len(headers))]

    def render(cells: Sequence[str]) -> str:
        # Text columns are left-aligned, numeric ones right-aligned.
        return " | ".join(
            cell.ljust(width) if i < 2 else cell.rjust(width)
            for i, (cell, width) in enumerate(zip(cells, widths, strict=True))
        )

    separator = "-+-".join("-" * width for width in widths)
    return "\n".join([render(headers), separator, *(render(row) for row in rows)])


def main(argv: Sequence[str] | None = None, matcher: Matcher | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--cases",
        type=Path,
        default=CASES_MANIFEST,
        help="path to the cases manifest (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    cases = load_cases(args.cases)
    results = run_cases(cases, matcher or get_matcher())

    print(format_table(results))
    print()
    for (upper, lower), margin in tier_margins(results).items():
        print(f"Margin {upper} > {lower}: {margin:+d} points")

    violations = find_ordering_violations(results)
    print()
    if violations:
        print(f"FAIL: {len(violations)} ordering violation(s)")
        for violation in violations:
            print(f"  - {violation.describe()}")
        return 1
    print(f"OK: {len(results)} cases ranked consistently by tier")
    return 0


if __name__ == "__main__":
    sys.exit(main())
