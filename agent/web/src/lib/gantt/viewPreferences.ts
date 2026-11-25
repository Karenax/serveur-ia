/**
 * Filtres et préférences de la vue Diagramme (GAN-E10).
 *
 * Le filtrage ne touche jamais aux tâches : il choisit ce qui s'affiche. Un
 * groupe reste visible dès qu'un de ses descendants est retenu, pour que la
 * hiérarchie garde un sens. La dernière vue est mémorisée par projet et par
 * opérateur ; l'identité de l'opérateur vient du parent, faute d'un identifiant
 * exposé par la session.
 */
import type { Tache, TacheProjetee } from "./types";

export type Avancement = "tous" | "non_commence" | "en_cours" | "termine";

export type Filtre = {
  recherche: string;
  avancement: Avancement;
  echeance: string;
  retard: boolean;
  responsable: string;
  cheminCritique: boolean;
  dateAtteindre: string;
};

export const FILTRE_VIDE: Filtre = {
  recherche: "",
  avancement: "tous",
  echeance: "",
  retard: false,
  responsable: "",
  cheminCritique: false,
  dateAtteindre: "",
};

/** Normalise pour comparer sans casse ni accents. */
export const sansAccents = (valeur: string) =>
  valeur
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("fr");

export function filtreActif(filtre: Filtre): boolean {
  return (
    filtre.recherche.trim() !== "" ||
    filtre.avancement !== "tous" ||
    filtre.echeance !== "" ||
    filtre.retard ||
    filtre.responsable !== "" ||
    filtre.cheminCritique ||
    filtre.dateAtteindre !== ""
  );
}

const dansAvancement = (avancement: number, choix: Avancement) =>
  choix === "tous" ||
  (choix === "non_commence" && avancement === 0) ||
  (choix === "en_cours" && avancement > 0 && avancement < 100) ||
  (choix === "termine" && avancement >= 100);

/**
 * Retourne les tâches à afficher. `critiques` vient du calcul serveur ; vide, le
 * filtre ne s'applique pas, ce qui vaut mieux qu'un résultat inventé.
 */
export function filtrerTaches(
  taches: Tache[],
  projection: TacheProjetee[],
  filtre: Filtre,
  options: { critiques?: string[]; aujourdhui?: string } = {},
): Tache[] {
  if (!filtreActif(filtre)) return taches;
  const parCle = new Map(projection.map((valeur) => [valeur.cle, valeur]));
  const critiques = new Set(options.critiques ?? []);
  const aujourdhui = options.aujourdhui ?? new Date().toISOString().slice(0, 10);
  const recherche = sansAccents(filtre.recherche.trim());

  const retenues = new Set<string>();
  for (const tache of taches) {
    if (tache.type === "groupe") continue;
    const projetee = parCle.get(tache.cle);
    const fin = projetee?.fin_affichee ?? null;
    if (recherche && !sansAccents(tache.nom).includes(recherche) && !sansAccents(tache.cle).includes(recherche)) {
      continue;
    }
    if (!dansAvancement(tache.avancement, filtre.avancement)) continue;
    if (filtre.responsable && tache.responsable !== filtre.responsable) continue;
    if (filtre.echeance && (!fin || fin > filtre.echeance)) continue;
    if (filtre.retard && (!fin || fin >= aujourdhui || tache.avancement >= 100)) continue;
    if (filtre.cheminCritique && critiques.size > 0 && !critiques.has(tache.cle)) continue;
    if (filtre.dateAtteindre) {
      const debut = tache.debut;
      if (!debut || !fin || debut > filtre.dateAtteindre || fin < filtre.dateAtteindre) continue;
    }
    retenues.add(tache.cle);
  }

  // Un groupe reste visible si un descendant est retenu, même replié.
  const parents = new Map(taches.map((tache) => [tache.cle, tache.parent]));
  const groupes = new Set<string>();
  for (const cle of [...retenues]) {
    let parent = parents.get(cle) ?? null;
    while (parent) {
      groupes.add(parent);
      parent = parents.get(parent) ?? null;
    }
  }
  return taches.filter((tache) => retenues.has(tache.cle) || groupes.has(tache.cle));
}

/** Clé de stockage : projet et opérateur, jamais la même entre deux comptes. */
export function clePreferences(projectId: string, operateur: string): string {
  return `kiara.gantt.vue.${operateur}.${projectId}`;
}

export function chargerVue(
  stockage: Pick<Storage, "getItem">,
  projectId: string,
  operateur: string,
): Filtre {
  try {
    const brut = stockage.getItem(clePreferences(projectId, operateur));
    if (!brut) return { ...FILTRE_VIDE };
    const valeur = JSON.parse(brut) as Partial<Filtre>;
    return { ...FILTRE_VIDE, ...valeur };
  } catch {
    return { ...FILTRE_VIDE };
  }
}

export function enregistrerVue(
  stockage: Pick<Storage, "setItem">,
  projectId: string,
  operateur: string,
  filtre: Filtre,
): void {
  try {
    stockage.setItem(clePreferences(projectId, operateur), JSON.stringify(filtre));
  } catch {
    /* stockage plein ou refusé : la vue reste utilisable sans mémoire */
  }
}
