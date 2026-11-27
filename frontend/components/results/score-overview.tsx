"use client";

import { useEffect, useState } from "react";

import type { MatchScoreBreakdown, SubScore } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const ANIMATION_MS = 1200;

/** Eased progress from 0 to 1 after mount; jumps to 1 when the user prefers reduced motion. */
function useEntranceProgress(durationMs: number): number {
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setProgress(1);
      return;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min((now - start) / durationMs, 1);
      setProgress(1 - (1 - t) ** 3); // ease-out cubic
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [durationMs]);

  return progress;
}

export function scoreTone(score: number): { text: string; stroke: string; label: string } {
  if (score >= 70)
    return { text: "text-success", stroke: "stroke-success", label: "Très bon profil" };
  if (score >= 40)
    return { text: "text-warning", stroke: "stroke-warning", label: "Profil partiel" };
  return { text: "text-destructive", stroke: "stroke-destructive", label: "Profil éloigné" };
}

function ScoreGauge({ score, progress }: { score: number; progress: number }) {
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const tone = scoreTone(score);
  const shown = score * progress;
  return (
    <div
      className="relative size-40 shrink-0"
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={score}
      aria-label={`Score global : ${score} sur 100`}
    >
      <svg viewBox="0 0 120 120" className="size-full -rotate-90" aria-hidden>
        <circle cx="60" cy="60" r={radius} fill="none" strokeWidth="10" className="stroke-muted" />
        <circle
          cx="60"
          cy="60"
          r={radius}
          fill="none"
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - shown / 100)}
          className={tone.stroke}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center" aria-hidden>
        <span className={cn("text-5xl font-semibold tabular-nums", tone.text)}>
          {Math.round(shown)}
        </span>
        <span className="text-xs text-muted-foreground">sur 100</span>
      </div>
    </div>
  );
}

function SubScoreRow({
  label,
  hint,
  subScore,
  progress,
}: {
  label: string;
  hint: string;
  subScore: SubScore;
  progress: number;
}) {
  const shown = subScore.score * progress;
  return (
    <li className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="font-medium">{label}</span>
        <span className="shrink-0 tabular-nums">
          <span className="font-semibold">{Math.round(shown)}</span>
          <span className="text-muted-foreground"> / 100</span>
        </span>
      </div>
      <div
        className="h-2 overflow-hidden rounded-full bg-muted"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={subScore.score}
        aria-label={label}
      >
        <div className="h-full rounded-full bg-primary" style={{ width: `${shown}%` }} />
      </div>
      <p className="text-xs text-muted-foreground">
        {hint} · Poids {Math.round(subScore.weight * 100)} %
      </p>
    </li>
  );
}

export function ScoreOverview({
  score,
  breakdown,
  summary,
  skillsLine,
}: {
  score: number;
  breakdown: MatchScoreBreakdown;
  summary: string | null;
  skillsLine: string;
}) {
  const progress = useEntranceProgress(ANIMATION_MS);
  const tone = scoreTone(score);
  const section = breakdown.section_similarity;
  const sectionHint =
    section.cv_experience_found && section.job_missions_found
      ? "Expériences du CV comparées aux missions de l’offre"
      : "Section non détectée : textes complets comparés";

  return (
    <div className="grid gap-8 lg:grid-cols-[auto_1fr] lg:items-center">
      <div className="flex flex-col items-center gap-6 sm:flex-row lg:flex-col xl:flex-row">
        <ScoreGauge score={score} progress={progress} />
        <div className="max-w-sm space-y-2 text-center sm:text-left lg:text-center xl:text-left">
          <p className="text-sm text-muted-foreground">Score de correspondance</p>
          <p className={cn("text-2xl font-semibold tracking-tight", tone.text)}>{tone.label}</p>
          <p className="text-sm text-muted-foreground">{skillsLine}</p>
          {summary && <p className="text-pretty text-sm leading-relaxed">{summary}</p>}
        </div>
      </div>

      <ul className="space-y-5 lg:border-l lg:pl-8">
        <SubScoreRow
          label="Couverture des compétences"
          hint="Compétences de l’offre présentes dans le CV"
          subScore={breakdown.skills_coverage}
          progress={progress}
        />
        <SubScoreRow
          label="Proximité sémantique"
          hint="Ressemblance globale entre le CV et l’offre"
          subScore={breakdown.semantic_similarity}
          progress={progress}
        />
        <SubScoreRow
          label="Expérience et missions"
          hint={sectionHint}
          subScore={section}
          progress={progress}
        />
      </ul>
    </div>
  );
}
