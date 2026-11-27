import {
  ChartNoAxesColumn,
  CircleCheck,
  CircleX,
  Lightbulb,
  MessageCircleQuestion,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";

import { CategoryRadar } from "@/components/results/category-radar";
import { ScoreOverview } from "@/components/results/score-overview";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  LLM_ERROR_MESSAGES,
  PRIORITY_LABELS,
  QUESTION_CATEGORY_LABELS,
  SKILL_CATEGORY_LABELS,
} from "@/lib/api/labels";
import type {
  AnalyzeResponse,
  InterviewQuestion,
  MatchResult,
  Recommendation,
  RecommendationPriority,
  Skill,
} from "@/lib/api/types";
import { coverageByCategory, groupSkillsByCategory, sortByPriority } from "@/lib/results";
import { cn } from "@/lib/utils";

function Section({
  icon,
  title,
  description,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("break-inside-avoid", className)}>
      <CardHeader className="pb-4">
        <CardTitle className="flex items-center gap-2 text-base">
          {icon}
          {title}
        </CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function skillsLine(match: MatchResult): string {
  const found = match.matched_skills.length;
  const required = found + match.missing_skills.length;
  if (required === 0) return "Aucune compétence identifiable n’a été détectée dans l’offre.";
  const plural = found > 1;
  return `${found} compétence${plural ? "s" : ""} sur ${required} demandée${required > 1 ? "s" : ""} par l’offre ${plural ? "sont présentes" : "est présente"} dans votre CV.`;
}

function GroupedSkills({
  skills,
  empty,
  tone,
}: {
  skills: Skill[];
  empty: string;
  tone: "found" | "missing";
}) {
  const groups = groupSkillsByCategory(skills);
  if (groups.length === 0) {
    return <p className="text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <div className="space-y-4">
      {groups.map((group) => (
        <div key={group.category} className="space-y-2">
          <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {SKILL_CATEGORY_LABELS[group.category]}
            <span className="ml-1.5 tabular-nums">({group.skills.length})</span>
          </h4>
          <ul className="flex flex-wrap gap-2">
            {group.skills.map((skill) => (
              <li key={skill.name}>
                <Badge
                  variant="outline"
                  className={cn(
                    "font-medium",
                    tone === "found"
                      ? "border-success/30 bg-success/10 text-success"
                      : "border-destructive/30 bg-destructive/10 text-destructive",
                  )}
                >
                  {skill.name}
                </Badge>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

const PRIORITY_STYLES: Record<RecommendationPriority, { badge: string; accent: string }> = {
  high: {
    badge: "border-destructive/30 bg-destructive/10 text-destructive",
    accent: "border-l-destructive",
  },
  medium: {
    badge: "border-warning/30 bg-warning/10 text-warning",
    accent: "border-l-warning",
  },
  low: {
    badge: "border-border bg-muted text-muted-foreground",
    accent: "border-l-muted-foreground/40",
  },
};

function RecommendationCards({ recommendations }: { recommendations: Recommendation[] }) {
  return (
    <ol className="grid gap-4 md:grid-cols-2">
      {sortByPriority(recommendations).map((recommendation, index) => {
        const style = PRIORITY_STYLES[recommendation.priority];
        return (
          <li
            key={index}
            className={cn(
              "flex break-inside-avoid flex-col gap-3 rounded-lg border border-l-4 bg-card p-4",
              style.accent,
            )}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-semibold">{recommendation.cv_section}</h4>
              <Badge variant="outline" className={style.badge}>
                {PRIORITY_LABELS[recommendation.priority]}
              </Badge>
            </div>
            <p className="text-sm text-muted-foreground">{recommendation.issue}</p>
            <p className="mt-auto rounded-md bg-muted/50 p-3 text-sm leading-relaxed">
              <span className="font-medium">Suggestion : </span>
              {recommendation.suggestion}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

function AnswerTip({ tip }: { tip: string }) {
  return (
    <div className="flex gap-2.5 rounded-md bg-muted/50 p-3 text-sm leading-relaxed">
      <Lightbulb className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <p>
        <span className="font-medium">Conseil de réponse : </span>
        {tip}
      </p>
    </div>
  );
}

function InterviewQuestions({ questions }: { questions: InterviewQuestion[] }) {
  return (
    <>
      {/* Closed accordion items are not rendered, so print gets a fully expanded copy. */}
      <Accordion type="multiple" className="print:hidden">
        {questions.map((item, index) => (
          <AccordionItem key={index} value={`question-${index}`} className="last:border-b-0">
            <AccordionTrigger className="gap-3 hover:no-underline hover:opacity-80">
              <span className="flex flex-1 items-start gap-3">
                <span className="w-5 shrink-0 tabular-nums text-muted-foreground">
                  {index + 1}.
                </span>
                <span className="flex-1 leading-relaxed">{item.question}</span>
              </span>
              <Badge variant="secondary" className="shrink-0 font-normal">
                {QUESTION_CATEGORY_LABELS[item.category]}
              </Badge>
            </AccordionTrigger>
            <AccordionContent className="pl-8">
              <AnswerTip tip={item.answer_tip} />
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>

      <ol className="hidden space-y-4 print:block">
        {questions.map((item, index) => (
          <li key={index} className="break-inside-avoid space-y-2">
            <p className="text-sm font-medium">
              {index + 1}. {item.question}{" "}
              <span className="font-normal text-muted-foreground">
                ({QUESTION_CATEGORY_LABELS[item.category]})
              </span>
            </p>
            <AnswerTip tip={item.answer_tip} />
          </li>
        ))}
      </ol>
    </>
  );
}

export function AnalysisResults({ result }: { result: AnalyzeResponse }) {
  const { match, llm_analysis: llm, llm_error: llmError } = result;

  return (
    <div className="space-y-6">
      <Card className="break-inside-avoid">
        <CardContent className="p-6">
          <ScoreOverview
            score={match.score}
            breakdown={match.breakdown}
            summary={llm?.summary ?? null}
            skillsLine={skillsLine(match)}
          />
        </CardContent>
      </Card>

      <div className="grid gap-6 md:grid-cols-2">
        <Section
          icon={<CircleCheck className="size-4 text-success" aria-hidden />}
          title="Compétences trouvées"
        >
          <GroupedSkills
            skills={match.matched_skills}
            tone="found"
            empty="Aucune compétence de l’offre n’a été trouvée dans votre CV."
          />
        </Section>
        <Section
          icon={<CircleX className="size-4 text-destructive" aria-hidden />}
          title="Compétences manquantes"
        >
          <GroupedSkills
            skills={match.missing_skills}
            tone="missing"
            empty="Votre CV couvre toutes les compétences détectées dans l’offre."
          />
        </Section>
      </div>

      <Section
        icon={<ChartNoAxesColumn className="size-4 text-muted-foreground" aria-hidden />}
        title="Couverture par catégorie"
        description="Pour chaque catégorie demandée par l’offre, la part des compétences présentes dans votre CV."
      >
        <CategoryRadar data={coverageByCategory(match)} />
      </Section>

      {llmError && (
        <Alert className="break-inside-avoid">
          <TriangleAlert className="size-4" />
          <AlertTitle>Analyse IA indisponible</AlertTitle>
          <AlertDescription className="text-muted-foreground">
            {LLM_ERROR_MESSAGES[llmError]} Le score et les compétences restent valables ; relancez
            l’analyse pour obtenir les recommandations et les questions d’entretien.
          </AlertDescription>
        </Alert>
      )}

      {llm && (
        <>
          {llm.strengths.length > 0 && (
            <Section
              icon={<Sparkles className="size-4 text-muted-foreground" aria-hidden />}
              title="Points forts"
            >
              <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed marker:text-muted-foreground">
                {llm.strengths.map((strength) => (
                  <li key={strength}>{strength}</li>
                ))}
              </ul>
            </Section>
          )}

          <Section
            icon={<Lightbulb className="size-4 text-muted-foreground" aria-hidden />}
            title="Recommandations"
            description="Triées par priorité : commencez par le haut."
            className="break-inside-auto"
          >
            <RecommendationCards recommendations={llm.recommendations} />
          </Section>

          <Section
            icon={<MessageCircleQuestion className="size-4 text-muted-foreground" aria-hidden />}
            title="Questions d’entretien probables"
            description="Cliquez sur une question pour afficher le conseil de réponse."
            className="break-inside-auto"
          >
            <InterviewQuestions questions={llm.interview_questions} />
          </Section>
        </>
      )}
    </div>
  );
}
