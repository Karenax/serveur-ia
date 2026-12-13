import type { ErpSourceHealth } from "./api";

const labels: Record<ErpSourceHealth["status"], string> = {
  current: "",
  empty: "Aucune ligne réelle",
  missing: "Données non renseignées",
  partial: "Données partielles",
  stale: "Dernières données connues",
  ambiguous: "Affaire ambiguë",
  invalid: "Source invalide",
  unverified: "Source non vérifiée",
};

export function erpSourceLabel(health: ErpSourceHealth, formatDay: (value: string) => string | null) {
  const name = health.source === "sage" ? "Sage" : "XProji";
  const day = health.source_date ? formatDay(health.source_date) : "";
  return [name, day, labels[health.status]].filter(Boolean).join(" · ");
}
