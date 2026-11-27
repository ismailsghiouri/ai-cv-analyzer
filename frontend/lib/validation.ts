// Client-side checks mirroring the backend limits (backend/app/core/config.py), so the
// user gets immediate feedback. The backend stays the source of truth and re-validates.

export const MAX_CV_SIZE_MB = 5;
export const MAX_CV_SIZE_BYTES = MAX_CV_SIZE_MB * 1024 * 1024;
export const JOB_OFFER_MIN_CHARS = 50;
export const JOB_OFFER_MAX_CHARS = 20_000;

const ACCEPTED_EXTENSIONS = [".pdf", ".docx"] as const;
const ACCEPTED_MIME_TYPES = [
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
] as const;

/** Value for the `accept` attribute of the file input. */
export const CV_ACCEPT = [...ACCEPTED_EXTENSIONS, ...ACCEPTED_MIME_TYPES].join(",");

/** Returns a French error message, or `null` when the file is acceptable. */
export function validateCvFile(file: File): string | null {
  const name = file.name.toLowerCase();
  // Browsers sometimes report an empty MIME type (DOCX on Windows), so the extension decides.
  if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return "Format non pris en charge. Choisissez un fichier PDF ou DOCX.";
  }
  if (file.size === 0) {
    return "Le fichier est vide.";
  }
  if (file.size > MAX_CV_SIZE_BYTES) {
    return `Le fichier dépasse la taille maximale autorisée (${MAX_CV_SIZE_MB} Mo).`;
  }
  return null;
}

/** Returns a French error message, or `null` when the job offer is acceptable. */
export function validateJobOffer(text: string): string | null {
  const length = text.trim().length;
  if (length === 0) {
    return "Veuillez coller le texte de l’offre d’emploi.";
  }
  if (length < JOB_OFFER_MIN_CHARS) {
    return `L’offre d’emploi est trop courte : collez au moins ${JOB_OFFER_MIN_CHARS} caractères.`;
  }
  if (length > JOB_OFFER_MAX_CHARS) {
    return `L’offre d’emploi est trop longue : ${JOB_OFFER_MAX_CHARS.toLocaleString("fr-FR")} caractères maximum.`;
  }
  return null;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
  }
  return `${(bytes / (1024 * 1024)).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;
}
