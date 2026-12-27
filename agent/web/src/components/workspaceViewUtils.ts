import { userError } from "../lib/userErrors";

export const errorMessage = (error: unknown) => userError(error, "Le contenu demandé n’est pas disponible. Réessayez.");
export const dateLabel = (value?: string | null) => {
  if (!value) return "Date non précisée";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("fr-FR", {day: "numeric", month: "short", year: "numeric"}).format(date);
};
