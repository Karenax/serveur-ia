/**
 * Chemin critique et marges (GAN-F08).
 *
 * Calcul en jours sur le graphe des liens, comme le moteur : une tâche est
 * critique quand sa marge totale est nulle. Le calcul est borné et refuse un
 * cycle en le nommant au lieu de boucler. Les dates du planning ne sont pas
 * réécrites : seules les marges sont déduites des durées et des liens.
 */
import type { Lien, Tache } from "./types";

export type CheminCritique = {
  critiques: string[];
  marges: Record<string, number>;
  ordre: string[];
  cycle: string[] | null;
  debutAuPlusTot: Record<string, number>;
  finAuPlusTard: Record<string, number>;
};

const BORNE_TACHES = 2000;

export function cheminCritique(taches: Tache[], liens: Lien[]): CheminCritique {
  const candidates = taches.filter((tache) => tache.type !== "groupe").slice(0, BORNE_TACHES);
  const parCle = new Map(candidates.map((tache) => [tache.cle, tache]));
  const successeurs = new Map<string, { cle: string; decalage: number }[]>();
  const predecesseurs = new Map<string, { cle: string; decalage: number }[]>();
  for (const lien of liens) {
    if (!parCle.has(lien.predecesseur) || !parCle.has(lien.successeur)) continue;
    const liste = successeurs.get(lien.predecesseur) ?? [];
    liste.push({ cle: lien.successeur, decalage: lien.decalage });
    successeurs.set(lien.predecesseur, liste);
    const amont = predecesseurs.get(lien.successeur) ?? [];
    amont.push({ cle: lien.predecesseur, decalage: lien.decalage });
    predecesseurs.set(lien.successeur, amont);
  }

  // Tri topologique : un cycle est nommé au lieu d'être ignoré.
  const degres = new Map<string, number>();
  for (const tache of candidates) degres.set(tache.cle, (predecesseurs.get(tache.cle) ?? []).length);
  const file = candidates.filter((tache) => (degres.get(tache.cle) ?? 0) === 0).map((t) => t.cle);
  const ordre: string[] = [];
  while (file.length > 0) {
    const cle = file.shift()!;
    ordre.push(cle);
    for (const suivant of successeurs.get(cle) ?? []) {
      const reste = (degres.get(suivant.cle) ?? 1) - 1;
      degres.set(suivant.cle, reste);
      if (reste === 0) file.push(suivant.cle);
    }
  }
  if (ordre.length !== candidates.length) {
    const cycle = candidates.map((tache) => tache.cle).filter((cle) => !ordre.includes(cle));
    return { critiques: [], marges: {}, ordre, cycle, debutAuPlusTot: {}, finAuPlusTard: {} };
  }

  const dureeDe = (cle: string) => Math.max(1, parCle.get(cle)?.duree ?? 1);
  const debutAuPlusTot: Record<string, number> = {};
  for (const cle of ordre) {
    const amont = predecesseurs.get(cle) ?? [];
    debutAuPlusTot[cle] = amont.reduce(
      (maximum, lien) =>
        Math.max(maximum, (debutAuPlusTot[lien.cle] ?? 0) + dureeDe(lien.cle) + lien.decalage),
      0,
    );
  }
  const projet = Math.max(
    0,
    ...ordre.map((cle) => (debutAuPlusTot[cle] ?? 0) + dureeDe(cle)),
  );
  const finAuPlusTard: Record<string, number> = {};
  for (const cle of [...ordre].reverse()) {
    const aval = successeurs.get(cle) ?? [];
    finAuPlusTard[cle] =
      aval.length === 0
        ? projet
        : aval.reduce(
            (minimum, lien) =>
              Math.min(
                minimum,
                (finAuPlusTard[lien.cle] ?? projet) - dureeDe(lien.cle) - lien.decalage,
              ),
            Number.POSITIVE_INFINITY,
          );
  }
  const marges: Record<string, number> = {};
  const critiques: string[] = [];
  for (const cle of ordre) {
    const marge = finAuPlusTard[cle] - (debutAuPlusTot[cle] + dureeDe(cle));
    marges[cle] = marge;
    if (marge <= 0) critiques.push(cle);
  }
  return { critiques, marges, ordre, cycle: null, debutAuPlusTot, finAuPlusTard };
}

/** Niveaux du graphe PERT : chaque tâche est placée après tous ses prédécesseurs. */
export function niveaux(taches: Tache[], liens: Lien[]): Record<string, number> {
  const { ordre, cycle } = cheminCritique(taches, liens);
  if (cycle) return {};
  const rang: Record<string, number> = {};
  for (const cle of ordre) {
    const amont = liens.filter((lien) => lien.successeur === cle && rang[lien.predecesseur] !== undefined);
    rang[cle] = amont.length ? Math.max(...amont.map((lien) => rang[lien.predecesseur] + 1)) : 0;
  }
  return rang;
}
