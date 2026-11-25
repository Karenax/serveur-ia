/**
 * Coûts d'un planning (GAN-F04).
 *
 * Reprend la règle du moteur (`gantt/costs.py`) : le coût d'une affectation vaut
 * quotité × jours ouvrés de la tâche × heures par jour × taux horaire. Le taux
 * `standard` est retenu ; à défaut l'unique taux connu ; plusieurs taux sans
 * `standard` rendent le calcul indéterminé plutôt que deviné. Un coût saisi
 * remplace le calculé ; un groupe non saisi vaut la somme de ses enfants.
 * Les montants sont arrondis au centime, au plus proche.
 */
import type { Affectation, Calendrier, Ressource, Tache, TacheProjetee } from "./types";
import { joursDeLaTache } from "./resourceLoad";

export const HEURES_PAR_JOUR = 8;

export type CoutLigne = {
  cle: string;
  nom: string;
  type: "tache" | "jalon" | "groupe";
  jours: number;
  calcule: number;
  manuel: number | null;
  retenu: number;
  origine: "saisi" | "calcule" | "somme" | "sans-travail";
};

export type CoutsPlanning = {
  devise: string;
  lignes: CoutLigne[];
  total: number;
  totalCalcule: number;
  totalSaisi: number;
  avertissements: string[];
};

const centimes = (valeur: number) => Math.round(valeur * 100) / 100;

/** Taux horaire retenu pour une ressource, ou `null` si le calcul est indéterminé. */
export function tauxHoraire(ressource: Ressource): number | null {
  const entrees = Object.entries(ressource.taux ?? {});
  const standard = entrees.find(([nom]) => nom.trim().toLowerCase() === "standard");
  if (standard) return Number(standard[1]);
  if (entrees.length === 1) return Number(entrees[0][1]);
  return null;
}

export function calculerCouts({
  taches,
  projection,
  affectations,
  ressources,
  calendrier,
  devise,
}: {
  taches: Tache[];
  projection: TacheProjetee[];
  affectations: Affectation[];
  ressources: Ressource[];
  calendrier: Calendrier;
  devise: string;
}): CoutsPlanning {
  const projetees = new Map(projection.map((valeur) => [valeur.cle, valeur]));
  const parRessource = new Map(ressources.map((valeur) => [valeur.cle, valeur]));
  const avertissements: string[] = [];
  const calcule = new Map<string, number>();
  const jours = new Map<string, number>();

  for (const tache of taches) {
    const projetee = projetees.get(tache.cle);
    const nombre = projetee ? joursDeLaTache(projetee, calendrier).length : 0;
    jours.set(tache.cle, nombre);
    if (tache.type !== "tache" || nombre === 0) {
      calcule.set(tache.cle, 0);
      continue;
    }
    let somme = 0;
    for (const affectation of affectations.filter((valeur) => valeur.tache === tache.cle)) {
      const ressource = parRessource.get(affectation.ressource);
      if (!ressource) {
        avertissements.push(`${tache.nom} : ressource ${affectation.ressource} inconnue.`);
        continue;
      }
      const taux = tauxHoraire(ressource);
      if (taux === null) {
        avertissements.push(
          `${ressource.nom} : plusieurs taux sans « standard », coût de ${tache.nom} indéterminé.`,
        );
        continue;
      }
      somme += (affectation.charge / 100) * nombre * HEURES_PAR_JOUR * taux;
    }
    calcule.set(tache.cle, centimes(somme));
  }

  const parCle = new Map(taches.map((tache) => [tache.cle, tache]));
  const enfants = new Map<string, string[]>();
  for (const tache of taches) {
    if (!tache.parent) continue;
    enfants.set(tache.parent, [...(enfants.get(tache.parent) ?? []), tache.cle]);
  }

  const retenu = new Map<string, number>();
  const origine = new Map<string, CoutLigne["origine"]>();
  const calculerGroupe = (cle: string): number => {
    const deja = retenu.get(cle);
    if (deja !== undefined) return deja;
    const tache = parCle.get(cle);
    const manuel = tache?.cout_manuel === null || tache?.cout_manuel === undefined
      ? null
      : Number(tache.cout_manuel);
    if (manuel !== null && Number.isFinite(manuel)) {
      retenu.set(cle, centimes(manuel));
      origine.set(cle, "saisi");
      return centimes(manuel);
    }
    const descendants = enfants.get(cle) ?? [];
    if (descendants.length === 0) {
      const valeur = centimes(calcule.get(cle) ?? 0);
      retenu.set(cle, valeur);
      origine.set(cle, tache?.type === "tache" ? "calcule" : "sans-travail");
      return valeur;
    }
    const somme = centimes(descendants.reduce((total, enfant) => total + calculerGroupe(enfant), 0));
    retenu.set(cle, somme);
    origine.set(cle, "somme");
    return somme;
  };

  for (const tache of taches) calculerGroupe(tache.cle);

  const lignes: CoutLigne[] = taches.map((tache) => {
    const manuel = tache.cout_manuel === null ? null : Number(tache.cout_manuel);
    return {
      cle: tache.cle,
      nom: tache.nom,
      type: tache.type,
      jours: jours.get(tache.cle) ?? 0,
      calcule: calcule.get(tache.cle) ?? 0,
      manuel: manuel !== null && Number.isFinite(manuel) ? centimes(manuel) : null,
      retenu: retenu.get(tache.cle) ?? 0,
      origine: origine.get(tache.cle) ?? "sans-travail",
    };
  });

  const racines = taches.filter((tache) => !tache.parent);
  return {
    devise,
    lignes,
    total: centimes(racines.reduce((somme, tache) => somme + (retenu.get(tache.cle) ?? 0), 0)),
    totalCalcule: centimes(taches.reduce((somme, tache) => somme + (calcule.get(tache.cle) ?? 0), 0)),
    totalSaisi: centimes(
      taches.reduce((somme, tache) => {
        const manuel = tache.cout_manuel === null ? null : Number(tache.cout_manuel);
        return somme + (manuel !== null && Number.isFinite(manuel) ? centimes(manuel) : 0);
      }, 0),
    ),
    avertissements,
  };
}
