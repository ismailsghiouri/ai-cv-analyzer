// French labels for the stable identifiers returned by the backend.

import type {
  LLMErrorCode,
  QuestionCategory,
  RecommendationPriority,
  SkillCategory,
} from "@/lib/api/types";

export const LLM_ERROR_MESSAGES: Record<LLMErrorCode, string> = {
  llm_unavailable: "L’analyse IA n’est pas disponible sur ce serveur.",
  llm_timeout: "L’analyse IA a pris trop de temps et a été interrompue.",
  llm_invalid_response: "L’analyse IA a renvoyé une réponse inexploitable.",
  llm_service_error: "Le service d’analyse IA a rencontré une erreur.",
};

export const PRIORITY_LABELS: Record<RecommendationPriority, string> = {
  high: "Priorité haute",
  medium: "Priorité moyenne",
  low: "Priorité basse",
};

export const QUESTION_CATEGORY_LABELS: Record<QuestionCategory, string> = {
  technical: "Technique",
  behavioral: "Comportementale",
  weakness: "Points faibles",
};

// Also the display order of categories (taxonomy order).
export const SKILL_CATEGORY_LABELS: Record<SkillCategory, string> = {
  programming_languages: "Langages",
  frontend: "Frontend",
  backend: "Backend",
  mobile: "Mobile",
  databases: "Bases de données",
  cloud: "Cloud",
  devops: "DevOps",
  data: "Data",
  ai_ml: "IA / ML",
  testing: "Tests",
  tools: "Outils",
  methodologies: "Méthodologies",
  project_management: "Gestion de projet",
  security: "Sécurité",
  soft_skills: "Savoir-être",
  spoken_languages: "Langues",
};
