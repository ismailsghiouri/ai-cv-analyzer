"use client";

import { CircleAlert, CloudUpload, FileText, X } from "lucide-react";
import { useId, useRef, useState, type DragEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { CV_ACCEPT, MAX_CV_SIZE_MB, formatFileSize, validateCvFile } from "@/lib/validation";

interface CvDropzoneProps {
  file: File | null;
  onFileChange: (file: File | null) => void;
  disabled?: boolean;
}

export function CvDropzone({ file, onFileChange, disabled = false }: CvDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const errorId = useId();
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function accept(files: FileList | null): void {
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      setError("Déposez un seul fichier à la fois.");
      return;
    }
    const candidate = files[0];
    const validationError = validateCvFile(candidate);
    setError(validationError);
    if (!validationError) onFileChange(candidate);
  }

  function openPicker(): void {
    if (!disabled) inputRef.current?.click();
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>): void {
    event.preventDefault();
    if (!disabled) setIsDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>): void {
    // Ignore leave events fired when the pointer moves over a child element.
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setIsDragging(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>): void {
    event.preventDefault();
    setIsDragging(false);
    if (!disabled) accept(event.dataTransfer.files);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>): void {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openPicker();
    }
  }

  function clear(): void {
    setError(null);
    onFileChange(null);
    if (inputRef.current) inputRef.current.value = "";
  }

  return (
    <div className="space-y-2">
      <input
        ref={inputRef}
        type="file"
        accept={CV_ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(event) => {
          accept(event.target.files);
          // Allow re-selecting the same file after removing it.
          event.target.value = "";
        }}
      />

      {file ? (
        <div className="flex items-center gap-3 rounded-lg border bg-muted/40 p-4">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-md bg-background ring-1 ring-border">
            <FileText className="size-5 text-muted-foreground" aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{file.name}</p>
            <p className="text-xs text-muted-foreground">{formatFileSize(file.size)}</p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={clear}
            disabled={disabled}
            aria-label="Retirer le fichier"
          >
            <X />
          </Button>
        </div>
      ) : (
        <div
          role="button"
          tabIndex={disabled ? -1 : 0}
          aria-disabled={disabled}
          aria-describedby={error ? errorId : undefined}
          aria-label="Importer votre CV : cliquez ou déposez un fichier PDF ou DOCX"
          onClick={openPicker}
          onKeyDown={handleKeyDown}
          onDragEnter={handleDragOver}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors",
            "hover:border-muted-foreground/50 hover:bg-muted/40",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
            isDragging && "border-primary bg-muted/60",
            error && !isDragging && "border-destructive/60",
            disabled && "pointer-events-none opacity-50",
          )}
        >
          <div className="flex size-11 items-center justify-center rounded-full bg-muted">
            <CloudUpload className="size-5 text-muted-foreground" aria-hidden />
          </div>
          <div className="space-y-1">
            <p className="text-sm font-medium">
              {isDragging ? (
                "Déposez votre CV ici"
              ) : (
                <>
                  Glissez-déposez votre CV ou{" "}
                  <span className="underline underline-offset-4">parcourez vos fichiers</span>
                </>
              )}
            </p>
            <p className="text-xs text-muted-foreground">
              PDF ou DOCX · {MAX_CV_SIZE_MB} Mo maximum
            </p>
          </div>
        </div>
      )}

      {error && (
        <p id={errorId} role="alert" className="flex items-center gap-1.5 text-sm text-destructive">
          <CircleAlert className="size-4 shrink-0" aria-hidden />
          {error}
        </p>
      )}
    </div>
  );
}
