"use client";

import { CircleAlert, FileDown, RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { AnalysisProgress } from "@/components/analysis-progress";
import { AnalysisResults } from "@/components/analysis-results";
import { CvDropzone } from "@/components/cv-dropzone";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, api, isAbortError } from "@/lib/api/client";
import type { AnalyzeResponse } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { JOB_OFFER_MAX_CHARS, validateJobOffer } from "@/lib/validation";

type State =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; result: AnalyzeResponse }
  | { status: "error"; message: string };

const UNEXPECTED_ERROR = "Une erreur inattendue est survenue. Veuillez réessayer.";

export function CvAnalyzer() {
  const jobOfferId = useId();
  const jobOfferErrorId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [jobOffer, setJobOffer] = useState("");
  const [showFieldErrors, setShowFieldErrors] = useState(false);
  const [state, setState] = useState<State>({ status: "idle" });
  const abortRef = useRef<AbortController | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  const isLoading = state.status === "loading";
  const jobOfferError = validateJobOffer(jobOffer);
  const jobOfferLength = jobOffer.trim().length;

  // A file dropped next to the dropzone would otherwise make the browser open it.
  useEffect(() => {
    const prevent = (event: DragEvent) => event.preventDefault();
    window.addEventListener("dragover", prevent);
    window.addEventListener("drop", prevent);
    return () => {
      window.removeEventListener("dragover", prevent);
      window.removeEventListener("drop", prevent);
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (state.status === "success") {
      resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [state.status]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setShowFieldErrors(true);
    if (!file || jobOfferError) return;

    const controller = new AbortController();
    abortRef.current = controller;
    setState({ status: "loading" });
    try {
      const result = await api.analyze(file, jobOffer.trim(), controller.signal);
      setState({ status: "success", result });
    } catch (error) {
      if (isAbortError(error)) {
        setState({ status: "idle" });
        return;
      }
      setState({
        status: "error",
        message: error instanceof ApiError ? error.message : UNEXPECTED_ERROR,
      });
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }

  function reset(): void {
    setFile(null);
    setJobOffer("");
    setShowFieldErrors(false);
    setState({ status: "idle" });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // Uses the browser's print dialog ("Enregistrer au format PDF"): the PDF keeps real,
  // selectable text and the print stylesheet hides the form and the app chrome.
  function exportPdf(): void {
    const previousTitle = document.title;
    // Browsers use the document title as the default PDF file name.
    document.title = `Analyse CV - ${new Date().toLocaleDateString("fr-FR").replaceAll("/", "-")}`;
    window.addEventListener("afterprint", () => (document.title = previousTitle), { once: true });
    window.print();
  }

  return (
    <div className="space-y-8">
      <form onSubmit={handleSubmit} noValidate className="print:hidden">
        <Card>
          <CardContent className="grid gap-6 p-6 lg:grid-cols-2">
            <section className="space-y-3">
              <div className="space-y-1">
                <h2 className="text-sm font-medium">1. Votre CV</h2>
                <p className="text-sm text-muted-foreground">
                  Le fichier est analysé en mémoire et n’est jamais conservé.
                </p>
              </div>
              <CvDropzone file={file} onFileChange={setFile} disabled={isLoading} />
              {showFieldErrors && !file && (
                <p role="alert" className="flex items-center gap-1.5 text-sm text-destructive">
                  <CircleAlert className="size-4 shrink-0" aria-hidden />
                  Veuillez joindre votre CV (PDF ou DOCX).
                </p>
              )}
            </section>

            <section className="flex flex-col space-y-3">
              <div className="space-y-1">
                <label htmlFor={jobOfferId} className="text-sm font-medium">
                  2. L’offre d’emploi
                </label>
                <p className="text-sm text-muted-foreground">
                  Collez le texte complet : missions, profil recherché, compétences.
                </p>
              </div>
              <Textarea
                id={jobOfferId}
                value={jobOffer}
                onChange={(event) => setJobOffer(event.target.value)}
                disabled={isLoading}
                placeholder="Nous recherchons un développeur ou une développeuse…"
                aria-invalid={showFieldErrors && jobOfferError !== null}
                aria-describedby={jobOfferErrorId}
                className={cn(
                  "min-h-[220px] flex-1 resize-y leading-relaxed",
                  showFieldErrors && jobOfferError && "border-destructive/60",
                )}
              />
              <div id={jobOfferErrorId} className="flex items-start justify-between gap-4 text-sm">
                <span className="flex items-center gap-1.5 text-destructive">
                  {showFieldErrors && jobOfferError && (
                    <>
                      <CircleAlert className="size-4 shrink-0" aria-hidden />
                      {jobOfferError}
                    </>
                  )}
                </span>
                <span
                  className={cn(
                    "shrink-0 tabular-nums text-muted-foreground",
                    jobOfferLength > JOB_OFFER_MAX_CHARS && "text-destructive",
                  )}
                >
                  {jobOfferLength.toLocaleString("fr-FR")} /{" "}
                  {JOB_OFFER_MAX_CHARS.toLocaleString("fr-FR")}
                </span>
              </div>
            </section>
          </CardContent>

          <div className="flex flex-col-reverse gap-3 border-t p-6 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-muted-foreground">
              L’analyse prend généralement entre 10 et 30 secondes.
            </p>
            <div className="flex flex-col gap-2 sm:flex-row">
              {isLoading && (
                <Button type="button" variant="ghost" onClick={() => abortRef.current?.abort()}>
                  Annuler
                </Button>
              )}
              <Button type="submit" size="lg" disabled={isLoading} className="sm:min-w-40">
                <Sparkles />
                {isLoading ? "Analyse en cours…" : "Analyser"}
              </Button>
            </div>
          </div>
        </Card>
      </form>

      {isLoading && (
        <Card className="animate-in fade-in-0 slide-in-from-bottom-2">
          <CardHeader className="pb-4">
            <CardTitle className="text-base">Analyse en cours</CardTitle>
            <CardDescription>Merci de patienter, ne fermez pas la page.</CardDescription>
          </CardHeader>
          <CardContent>
            <AnalysisProgress />
          </CardContent>
        </Card>
      )}

      {state.status === "error" && (
        <Alert variant="destructive" className="animate-in fade-in-0">
          <CircleAlert className="size-4" />
          <AlertTitle>L’analyse a échoué</AlertTitle>
          <AlertDescription>{state.message}</AlertDescription>
        </Alert>
      )}

      {state.status === "success" && (
        <div ref={resultsRef} className="scroll-mt-20 space-y-4 animate-in fade-in-0">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <h2 className="text-xl font-semibold tracking-tight">Résultats de l’analyse</h2>
            <div className="flex gap-2 print:hidden">
              <Button variant="outline" size="sm" onClick={exportPdf}>
                <FileDown />
                Exporter en PDF
              </Button>
              <Button size="sm" onClick={reset}>
                <RotateCcw />
                Nouvelle analyse
              </Button>
            </div>
          </div>
          <AnalysisResults result={state.result} />
        </div>
      )}
    </div>
  );
}
