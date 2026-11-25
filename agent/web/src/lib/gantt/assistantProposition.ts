/**
 * Proposition de l'assistant, relue depuis un lien (GAN-H05).
 *
 * Une proposition voyage comme un reçu signé : le texte du chat ou un lien ne
 * portent jamais les dates, seulement ce reçu. L'écran du planning le relit par
 * `/gantt/assistant/revue`, qui recalcule les lignes et les dates avec le moteur,
 * puis affiche la revue telle quelle. Un reçu expiré, d'un autre opérateur ou
 * d'une révision dépassée est refusé par le serveur, pas filtré ici.
 */
export type LigneRevue = {
  cle: string;
  nom: string;
  avant: string | null;
  apres: string | null;
  raison: string;
};

export type RevueProposition = {
  projet: string;
  revision: number;
  intention: string;
  lignes: LigneRevue[];
  tronquee: boolean;
  refus: { code: string; message: string } | null;
  recu: string;
  empreinte: string;
  expire_le: number;
  operateur: string;
  conversation: string;
  perimee: boolean;
};

/** Forme attendue par la revue de l'écran : mêmes champs, aucune donnée inventée. */
export type PropositionAssistant = {
  recu: string;
  intention: string;
  revision: number;
  empreinte: string;
  operations: number;
  lignes: LigneRevue[];
};

/** Paramètre d'URL qui porte le reçu, pour un lien venu du chat. */
export const PARAMETRE_PROPOSITION = "proposition";

const RECU = /^[A-Za-z0-9_-]{16,20000}$/;

/** Reçu porté par l'URL, ou `null` : un lien incomplet n'ouvre rien. */
export function recuDepuisUrl(recherche: string): string | null {
  const parametres = new URLSearchParams(recherche.startsWith("?") ? recherche.slice(1) : recherche);
  const recu = parametres.get(PARAMETRE_PROPOSITION)?.trim() ?? "";
  return RECU.test(recu) ? recu : null;
}

/** Lien à partager depuis le chat : le reçu seul, jamais les dates calculées. */
export function lienProposition(chemin: string, recu: string): string {
  const base = chemin.split("?")[0];
  return `${base}?${PARAMETRE_PROPOSITION}=${encodeURIComponent(recu)}`;
}

/** Traduit une revue du serveur pour l'écran de revue. */
export function propositionDepuisRevue(revue: RevueProposition): PropositionAssistant {
  return {
    recu: revue.recu,
    intention: revue.intention,
    revision: revue.revision,
    empreinte: revue.empreinte,
    operations: revue.lignes.length,
    lignes: revue.lignes,
  };
}

/** Date lisible, sans changer le jour : « 2026-11-25 » devient « 25/11/2026 ». */
export function dateFr(jour: string | null): string {
  return jour ? jour.split("-").reverse().join("/") : "—";
}

/** Vrai quand le reçu est périmé d'après la revue, sans attendre l'acceptation. */
export function revuePerimee(revue: RevueProposition): boolean {
  return Boolean(revue.perimee) || revue.refus?.code === "revision_perimee";
}
