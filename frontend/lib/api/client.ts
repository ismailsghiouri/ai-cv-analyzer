import type { AnalyzeResponse, ErrorResponse, HealthResponse } from "@/lib/api/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const FALLBACK_ERROR_MESSAGE = "Une erreur inattendue est survenue. Veuillez réessayer.";
const NETWORK_ERROR_MESSAGE =
  "Impossible de joindre le serveur d’analyse. Vérifiez votre connexion ou réessayez dans un instant.";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string = "http_error",
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    "code" in value &&
    "message" in value &&
    typeof value.code === "string" &&
    typeof value.message === "string"
  );
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch (error) {
    // Cancellation is the caller's decision, not an error to report.
    if (isAbortError(error)) throw error;
    throw new ApiError(NETWORK_ERROR_MESSAGE, 0, "network_error");
  }
  if (!response.ok) {
    // Backend errors carry a French `message` ready to show to the user.
    const body: unknown = await response.json().catch(() => null);
    if (isErrorResponse(body)) {
      throw new ApiError(body.message, response.status, body.code);
    }
    throw new ApiError(FALLBACK_ERROR_MESSAGE, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  health: (): Promise<HealthResponse> => request<HealthResponse>("/health", { cache: "no-store" }),

  analyze: (cvFile: File, jobOffer: string, signal?: AbortSignal): Promise<AnalyzeResponse> => {
    const form = new FormData();
    form.append("cv_file", cvFile);
    form.append("job_offer", jobOffer);
    return request<AnalyzeResponse>("/api/analyze", { method: "POST", body: form, signal });
  },
};
