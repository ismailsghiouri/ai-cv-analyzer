"use client";

import { Check, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

// The backend answers in a single response, so progress is paced on the client from
// typical step durations. The last step stays active until the response arrives.
const STEPS = [
  { label: "Lecture du CV…", durationMs: 1500 },
  { label: "Extraction des compétences…", durationMs: 2500 },
  { label: "Analyse IA…", durationMs: null },
] as const;

export function AnalysisProgress() {
  const [current, setCurrent] = useState(0);

  useEffect(() => {
    const duration = STEPS[current].durationMs;
    if (duration === null) return;
    const timer = setTimeout(() => setCurrent((step) => step + 1), duration);
    return () => clearTimeout(timer);
  }, [current]);

  return (
    <ol className="space-y-3" aria-live="polite">
      {STEPS.map((step, index) => {
        const status = index < current ? "done" : index === current ? "active" : "pending";
        return (
          <li key={step.label} className="flex items-center gap-3 text-sm">
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full border transition-colors",
                status === "done" && "border-transparent bg-primary text-primary-foreground",
                status === "active" && "border-primary",
                status === "pending" && "border-border",
              )}
              aria-hidden
            >
              {status === "done" && <Check className="size-3.5" />}
              {status === "active" && <LoaderCircle className="size-3.5 animate-spin" />}
            </span>
            <span
              className={cn(
                status === "pending" && "text-muted-foreground",
                status === "active" && "font-medium",
              )}
            >
              {step.label}
              <span className="sr-only">
                {status === "done" ? " (terminé)" : status === "active" ? " (en cours)" : ""}
              </span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
