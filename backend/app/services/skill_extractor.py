"""Dictionary-based skill extraction with spaCy's PhraseMatcher.

Skills come from `app/data/skills_taxonomy.json`. Each entry has a canonical `name`,
optional `aliases` and optional `case_sensitive` surface forms:

- `name` and `aliases` match regardless of case and accents ("JS", "esprit d'equipe").
- `case_sensitive` forms only match with the exact casing. They are meant for names that
  are also common words ("Go", "Vue", "Spark", "REST"). When the name itself is listed
  there, it is not matched case-insensitively.

Every match is reported under the canonical name. Overlapping matches keep the longest
one, so "React Native" is not also counted as "React".
"""

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

import spacy
from pydantic import BaseModel, ConfigDict, Field, model_validator
from spacy.language import Language
from spacy.matcher import PhraseMatcher
from spacy.tokenizer import Tokenizer
from spacy.tokens import Doc, Span
from spacy.util import compile_infix_regex, compile_suffix_regex, filter_spans

from app.models.skill import Skill, SkillCategory, SkillExtractionResult

TAXONOMY_PATH = Path(__file__).resolve().parent.parent / "data" / "skills_taxonomy.json"

# The French tokenizer splits elisions ("d'AWS" -> "d'", "AWS") and handles English fine.
_TOKENIZER_LANG = "fr"
# Split on slashes and pipes anywhere ("C++/C#", "Python|SQL"), and detach a final period
# after a single capital letter ("... en R."), which is otherwise kept as an abbreviation.
_EXTRA_INFIXES = (r"[/|]",)
_EXTRA_SUFFIXES = (r"(?<=\b[A-Z])\.",)

_APOSTROPHES = str.maketrans({0x2018: "'", 0x2019: "'", 0x02BC: "'"})  # typographic -> ASCII
_WORD_HYPHEN_RE = re.compile(r"(?<=\w)-(?=\w)")
_WHITESPACE_RE = re.compile(r"\s+")


def fold(text: str) -> str:
    """Lowercase and strip accents, for case- and accent-insensitive comparison."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


class SkillDefinition(BaseModel):
    """One taxonomy entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()
    case_sensitive: tuple[str, ...] = ()

    def insensitive_forms(self) -> set[str]:
        """Surface forms matched regardless of case and accents.

        A hyphenated form also matches with a space ("front-end" / "front end").
        """
        forms = set(self.aliases)
        if self.name not in self.case_sensitive:
            forms.add(self.name)
        return forms | {_WORD_HYPHEN_RE.sub(" ", form) for form in forms}

    def all_forms(self) -> set[str]:
        return self.insensitive_forms() | set(self.case_sensitive)


class SkillTaxonomy(BaseModel):
    """The whole taxonomy, grouped by category."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    categories: dict[SkillCategory, list[SkillDefinition]]

    @model_validator(mode="after")
    def _check_unambiguous(self) -> "SkillTaxonomy":
        owners: dict[str, str] = {}
        for _, definition in self.iter_skills():
            for form in {definition.name, *definition.all_forms()}:
                key = _WHITESPACE_RE.sub(" ", fold(form)).strip()
                owner = owners.setdefault(key, definition.name)
                if owner != definition.name:
                    raise ValueError(f"'{form}' is used by both '{owner}' and '{definition.name}'.")
        return self

    def iter_skills(self) -> Iterable[tuple[SkillCategory, SkillDefinition]]:
        for category, definitions in self.categories.items():
            for definition in definitions:
                yield category, definition

    @property
    def size(self) -> int:
        return sum(len(definitions) for definitions in self.categories.values())


def load_taxonomy(path: Path = TAXONOMY_PATH) -> SkillTaxonomy:
    """Read and validate a taxonomy file."""
    return SkillTaxonomy.model_validate(json.loads(path.read_text(encoding="utf-8")))


class SkillExtractor:
    """Finds taxonomy skills in free text. Build once and reuse: setup is the costly part."""

    def __init__(self, taxonomy: SkillTaxonomy) -> None:
        self._nlp = _build_tokenizer_pipeline()
        # NORM is overwritten with the folded text in `_make_doc`, see `fold`.
        self._insensitive = PhraseMatcher(self._nlp.vocab, attr="NORM")
        self._sensitive = PhraseMatcher(self._nlp.vocab, attr="ORTH")
        self._skills: dict[int, tuple[str, SkillCategory]] = {}

        for category, definition in taxonomy.iter_skills():
            key = self._nlp.vocab.strings.add(definition.name)
            self._skills[key] = (definition.name, category)
            self._insensitive.add(
                definition.name, [self._make_doc(f) for f in definition.insensitive_forms()]
            )
            if definition.case_sensitive:
                self._sensitive.add(
                    definition.name, [self._make_doc(f) for f in definition.case_sensitive]
                )

    def extract(self, text: str) -> list[Skill]:
        """Return the skills found in `text`, most frequent first."""
        doc = self._make_doc(text)
        spans = [
            Span(doc, start, end, label=match_id)
            for matcher in (self._insensitive, self._sensitive)
            for match_id, start, end in matcher(doc)
        ]
        counts = Counter(span.label for span in filter_spans(spans))
        skills = [
            Skill(name=name, category=category, occurrences=count)
            for key, count in counts.items()
            for name, category in [self._skills[key]]
        ]
        return sorted(skills, key=lambda skill: (-skill.occurrences, skill.name.casefold()))

    def _make_doc(self, text: str) -> Doc:
        doc = self._nlp.make_doc(text.translate(_APOSTROPHES))
        for token in doc:
            token.norm_ = fold(token.text)
        return doc


def _build_tokenizer_pipeline() -> Language:
    nlp = spacy.blank(_TOKENIZER_LANG)
    tokenizer = nlp.tokenizer
    if not isinstance(tokenizer, Tokenizer):  # narrows spaCy's `Callable | Tokenizer`
        raise TypeError(f"Unexpected tokenizer type: {type(tokenizer)!r}")
    infixes = [*(nlp.Defaults.infixes or ()), *_EXTRA_INFIXES]
    suffixes = [*(nlp.Defaults.suffixes or ()), *_EXTRA_SUFFIXES]
    tokenizer.infix_finditer = compile_infix_regex(infixes).finditer
    tokenizer.suffix_search = compile_suffix_regex(suffixes).search
    return nlp


@lru_cache(maxsize=1)
def get_skill_extractor() -> SkillExtractor:
    """Return the shared extractor built from the bundled taxonomy."""
    return SkillExtractor(load_taxonomy())


def extract_skills(text: str) -> list[Skill]:
    """Return the taxonomy skills found in `text`, with their occurrence counts."""
    return get_skill_extractor().extract(text)


def extract_cv_and_offer_skills(cv_text: str, job_offer_text: str) -> SkillExtractionResult:
    """Extract skills from both the CV and the job offer."""
    extractor = get_skill_extractor()
    return SkillExtractionResult(
        cv_skills=extractor.extract(cv_text),
        job_offer_skills=extractor.extract(job_offer_text),
    )
