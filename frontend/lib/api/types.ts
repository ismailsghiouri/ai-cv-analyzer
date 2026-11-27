// Mirrors backend Pydantic schemas (backend/app/models).

export interface HealthResponse {
  status: "ok";
  version: string;
}

export interface ErrorResponse {
  code: string;
  message: string;
}

export type SkillCategory =
  | "programming_languages"
  | "frontend"
  | "backend"
  | "mobile"
  | "databases"
  | "cloud"
  | "devops"
  | "data"
  | "ai_ml"
  | "testing"
  | "tools"
  | "methodologies"
  | "project_management"
  | "security"
  | "soft_skills"
  | "spoken_languages";

export interface Skill {
  name: string;
  category: SkillCategory;
  occurrences: number;
}

export interface SkillExtractionResult {
  cv_skills: Skill[];
  job_offer_skills: Skill[];
}

export interface SubScore {
  score: number;
  weight: number;
}

export interface SectionSubScore extends SubScore {
  cv_experience_found: boolean;
  job_missions_found: boolean;
}

export interface MatchScoreBreakdown {
  skills_coverage: SubScore;
  semantic_similarity: SubScore;
  section_similarity: SectionSubScore;
}

export interface MatchResult {
  score: number;
  breakdown: MatchScoreBreakdown;
  matched_skills: Skill[];
  missing_skills: Skill[];
}

export type RecommendationPriority = "high" | "medium" | "low";

export interface Recommendation {
  cv_section: string;
  issue: string;
  suggestion: string;
  priority: RecommendationPriority;
}

export type QuestionCategory = "technical" | "behavioral" | "weakness";

export interface InterviewQuestion {
  category: QuestionCategory;
  question: string;
  answer_tip: string;
}

export interface LLMAnalysis {
  summary: string;
  strengths: string[];
  recommendations: Recommendation[];
  interview_questions: InterviewQuestion[];
}

export type LLMErrorCode =
  "llm_unavailable" | "llm_timeout" | "llm_invalid_response" | "llm_service_error";

export interface CVDocumentInfo {
  format: "pdf" | "docx";
  character_count: number;
}

export interface ProcessingTimes {
  parsing_ms: number;
  skill_extraction_ms: number;
  matching_ms: number;
  llm_analysis_ms: number;
  total_ms: number;
}

export interface AnalyzeResponse {
  document: CVDocumentInfo;
  skills: SkillExtractionResult;
  match: MatchResult;
  llm_analysis: LLMAnalysis | null;
  llm_error: LLMErrorCode | null;
  processing_times: ProcessingTimes;
}
