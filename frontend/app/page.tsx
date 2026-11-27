import { FileSearch } from "lucide-react";

import { ApiStatus } from "@/components/api-status";
import { CvAnalyzer } from "@/components/cv-analyzer";
import { ThemeToggle } from "@/components/theme-toggle";

export default function HomePage() {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-10 border-b bg-background/80 backdrop-blur print:hidden">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <FileSearch className="size-5" aria-hidden />
            AI CV Analyzer
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden sm:block">
              <ApiStatus />
            </div>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 space-y-8 px-4 py-10 sm:px-6 sm:py-14 print:max-w-none print:p-0">
        <div className="max-w-2xl space-y-3 print:hidden">
          <h1 className="text-balance text-3xl font-semibold tracking-tight sm:text-4xl">
            Votre CV correspond-il à l’offre ?
          </h1>
          <p className="text-pretty text-muted-foreground">
            Importez votre CV, collez une offre d’emploi et obtenez un score de correspondance, les
            compétences manquantes, des recommandations concrètes et les questions qu’on risque de
            vous poser en entretien.
          </p>
        </div>
        <CvAnalyzer />
      </main>
    </div>
  );
}
