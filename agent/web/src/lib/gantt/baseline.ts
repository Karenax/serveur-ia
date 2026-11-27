/**
 * Comparaison d'une baseline au planning courant (GAN-F07).
 *
 * Même règle que `gantt/baseline_projection.py` : une baseline garde ses dates,
 * l'écart se compte en jours, une baseline incomplète est signalée au lieu de
 * produire un faux écart. Rien n'est réécrit : la comparaison est une lecture.
 */
import type { TacheProjetee } from "./types";
import { ajouterJours } from "./timeScale";

export type TacheBaseline = { cle: string; nom?: string; debut: string | null; fin?: string | null; duree: number | null };
export type BaselineVue = { cle: string; nom: string; date: string | null; taches: TacheBaseline[] };

export type StatutEcart = "inchangee" | "deplacee" | "ajoutee" | "retiree" | "incomplete";

export type LigneEcart = {
  cle: string;
  nom: string;
  statut: StatutEcart;
  debutBaseline: string | null;
  debutCourant: string | null;
  ecartDebut: number | null;
  ecartFin: number | null;
  dureeBaseline: number | null;
  dureeCourante: number | null;
  motif: string | null;
};

export type Comparaison = {
  cle: string;
  nom: string;
  date: string | null;
  lignes: LigneEcart[];
  deplacees: number;
  ajoutees: number;
  retirees: number;
  inchangees: number;
  avertissements: string[];
};

const enJours = (a: string, b: string) =>
  Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);

export function finReference(tache: TacheBaseline): string | null {
  if (tache.fin !== undefined) return tache.fin;
  if (!tache.debut || tache.duree === null) return null;
  return ajouterJours(tache.debut, Math.max(0, tache.duree - 1));
}

export function comparerBaseline(baseline: BaselineVue, taches: TacheProjetee[]): Comparaison {
  const courantes = new Map(taches.map((tache) => [tache.cle, tache]));
  const anciennes = new Map(baseline.taches.map((tache) => [tache.cle, tache]));
  const cles = [...new Set([...anciennes.keys(), ...courantes.keys()])].sort();

  const lignes: LigneEcart[] = [];
  const avertissements: string[] = [];
  let deplacees = 0;
  let ajoutees = 0;
  let retirees = 0;
  let inchangees = 0;

  for (const cle of cles) {
    const ancienne = anciennes.get(cle);
    const courante = courantes.get(cle);
    const nom = courante?.nom ?? ancienne?.nom ?? cle;

    if (ancienne && !courante) {
      retirees += 1;
      lignes.push({
        cle,
        nom,
        statut: "retiree",
        debutBaseline: ancienne.debut,
        debutCourant: null,
        ecartDebut: null,
        ecartFin: null,
        dureeBaseline: ancienne.duree,
        dureeCourante: null,
        motif: "tâche absente du planning courant",
      });
      continue;
    }
    if (!ancienne && courante) {
      ajoutees += 1;
      lignes.push({
        cle,
        nom,
        statut: "ajoutee",
        debutBaseline: null,
        debutCourant: courante.debut,
        ecartDebut: null,
        ecartFin: null,
        dureeBaseline: null,
        dureeCourante: courante.duree,
        motif: "tâche absente de la baseline",
      });
      continue;
    }
    if (!ancienne || !courante) continue;

    const finBaseline = finReference(ancienne);
    if (!ancienne.debut || !finBaseline) {
      avertissements.push(`${nom} · dates de référence incomplètes`);
      lignes.push({
        cle,
        nom,
        statut: "incomplete",
        debutBaseline: ancienne.debut,
        debutCourant: courante.debut,
        ecartDebut: null,
        ecartFin: null,
        dureeBaseline: ancienne.duree,
        dureeCourante: courante.duree,
        motif: "dates absentes de la baseline",
      });
      continue;
    }

    const ecartDebut = courante.debut ? enJours(ancienne.debut, courante.debut) : null;
    const ecartFin =
      courante.fin_affichee && finBaseline ? enJours(finBaseline, courante.fin_affichee) : null;
    const bouge = (ecartDebut !== null && ecartDebut !== 0) || (ecartFin !== null && ecartFin !== 0);
    if (bouge) deplacees += 1;
    else inchangees += 1;
    lignes.push({
      cle,
      nom,
      statut: bouge ? "deplacee" : "inchangee",
      debutBaseline: ancienne.debut,
      debutCourant: courante.debut,
      ecartDebut,
      ecartFin,
      dureeBaseline: ancienne.duree,
      dureeCourante: courante.duree,
      motif: null,
    });
  }

  return {
    cle: baseline.cle,
    nom: baseline.nom,
    date: baseline.date,
    lignes,
    deplacees,
    ajoutees,
    retirees,
    inchangees,
    avertissements,
  };
}

export const libelleEcart = (jours: number | null) => {
  if (jours === null) return "—";
  if (jours === 0) return "à l'identique";
  const valeur = Math.abs(jours);
  const suffixe = valeur === 1 ? "jour" : "jours";
  return jours > 0 ? `+${valeur} ${suffixe}` : `−${valeur} ${suffixe}`;
};
