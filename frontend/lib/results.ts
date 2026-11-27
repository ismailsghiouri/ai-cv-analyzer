// Pure derivations of an analysis result for display.

import { SKILL_CATEGORY_LABELS } from "@/lib/api/labels";
import type {
  MatchResult,
  Recommendation,
  RecommendationPriority,
  Skill,
  SkillCategory,
} from "@/lib/api/types";

const CATEGORY_ORDER = Object.keys(SKILL_CATEGORY_LABELS) as SkillCategory[];

export interface SkillGroup {
  category: SkillCategory;
  skills: Skill[];
}

/** Groups skills by category, in taxonomy order, skipping empty categories. */
export function groupSkillsByCategory(skills: readonly Skill[]): SkillGroup[] {
  return CATEGORY_ORDER.map((category) => ({
    category,
    skills: skills.filter((skill) => skill.category === category),
  })).filter((group) => group.skills.length > 0);
}

export interface CategoryCoverage {
  category: SkillCategory;
  label: string;
  matched: number;
  required: number;
  /** Share of the offer's skills in this category found in the CV, 0-100. */
  coverage: number;
}

/** Coverage of each skill category required by the job offer, in taxonomy order. */
export function coverageByCategory(match: MatchResult): CategoryCoverage[] {
  const count = (skills: readonly Skill[], category: SkillCategory): number =>
    skills.filter((skill) => skill.category === category).length;

  return CATEGORY_ORDER.flatMap((category) => {
    const matched = count(match.matched_skills, category);
    const required = matched + count(match.missing_skills, category);
    if (required === 0) return [];
    return [
      {
        category,
        label: SKILL_CATEGORY_LABELS[category],
        matched,
        required,
        coverage: Math.round((matched / required) * 100),
      },
    ];
  });
}

const PRIORITY_RANK: Record<RecommendationPriority, number> = { high: 0, medium: 1, low: 2 };

/** Sorts recommendations from high to low priority, keeping the LLM order within a priority. */
export function sortByPriority(recommendations: readonly Recommendation[]): Recommendation[] {
  return [...recommendations].sort((a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]);
}
