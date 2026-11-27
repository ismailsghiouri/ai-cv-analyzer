"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api/client";

type Status = "loading" | "online" | "offline";

const LABELS: Record<Status, string> = {
  loading: "Connexion à l’API…",
  online: "API connectée",
  offline: "API injoignable",
};

const DOT_COLORS: Record<Status, string> = {
  loading: "bg-muted-foreground",
  online: "bg-green-500",
  offline: "bg-destructive",
};

export function ApiStatus() {
  const [status, setStatus] = useState<Status>("loading");

  useEffect(() => {
    api
      .health()
      .then(() => setStatus("online"))
      .catch(() => setStatus("offline"));
  }, []);

  return (
    <p className="flex items-center gap-2 text-sm text-muted-foreground">
      <span className={`h-2 w-2 rounded-full ${DOT_COLORS[status]}`} aria-hidden />
      {LABELS[status]}
    </p>
  );
}
