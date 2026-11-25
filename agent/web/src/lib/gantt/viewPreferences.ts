/**
 * Filtres et préférences de la vue Diagramme (GAN-E10).
 *
 * Le filtrage ne touche jamais aux tâches : il choisit ce qui s'affiche. Un
 * groupe reste visible dès qu'un de ses descendants est retenu, pour que la
 * hiérarchie garde un sens. La dernière vue est mémorisée par projet et par
 * opérateur ; l'identité de l'opérateur vient du parent, faute d'un identifiant
 * exposé par la session.
 *
 * Les autres réglages d'écran suivent la même règle : repères, colonnes et
 * période du diagramme, colonnes calculées, et références figées avec celle qui
 * s'affiche. Tout reste dans le navigateur, par projet et par compte ; une
 * valeur qui ne décrit plus un réglage possible est écartée plutôt qu'appliquée
 * à moitié.
 */
import type { BaselineVue, TacheBaseline } from "./baseline";
import { compiler } from "./formula";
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

/** Réglages d'écran autres que le filtre : mêmes règles de rangement. */
export function cleReglages(projectId: string, operateur: string, section: string): string {
  return `kiara.gantt.reglages.${section}.${operateur}.${projectId}`;
}

/**
 * Reprend une valeur enregistrée en écartant ce qui ne décrit plus un réglage
 * possible : clé inconnue, type changé, liste d'un autre genre. Le défaut
 * l'emporte alors, plutôt qu'un affichage à moitié appliqué.
 */
function accorder<T extends object>(defaut: T, valeur: unknown): T {
  const sortie: Record<string, unknown> = {};
  for (const [cle, reference] of Object.entries(defaut)) {
    sortie[cle] = Array.isArray(reference) ? [...reference] : reference;
  }
  if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) return sortie as T;
  const brut = valeur as Record<string, unknown>;
  for (const [cle, reference] of Object.entries(defaut)) {
    if (!(cle in brut)) continue;
    const candidate = brut[cle];
    if (Array.isArray(reference)) {
      if (Array.isArray(candidate) && candidate.every((item) => typeof item === typeof reference[0])) {
        sortie[cle] = candidate;
      }
    } else if (reference === null) {
      if (candidate === null || typeof candidate === "string") sortie[cle] = candidate;
    } else if (typeof candidate === typeof reference) {
      sortie[cle] = candidate;
    }
  }
  return sortie as T;
}

/**
 * Relit les réglages d'une section. `accepte` refuse une valeur complète mais
 * invraisemblable — une période inconnue, une colonne disparue — et rend alors
 * les défauts.
 */
export function chargerReglages<T extends object>(
  stockage: Pick<Storage, "getItem">,
  projectId: string,
  operateur: string,
  section: string,
  defaut: T,
  accepte?: (valeur: T) => boolean,
): T {
  try {
    const brut = stockage.getItem(cleReglages(projectId, operateur, section));
    if (!brut) return accorder(defaut, null);
    const valeur = accorder(defaut, JSON.parse(brut));
    return accepte && !accepte(valeur) ? accorder(defaut, null) : valeur;
  } catch {
    return accorder(defaut, null);
  }
}

export function enregistrerReglages<T extends object>(
  stockage: Pick<Storage, "setItem">,
  projectId: string,
  operateur: string,
  section: string,
  reglages: T,
): void {
  try {
    stockage.setItem(cleReglages(projectId, operateur, section), JSON.stringify(reglages));
  } catch {
    /* stockage plein ou refusé : l'écran reste utilisable sans mémoire */
  }
}

/** Colonnes calculées déclarées à l'écran, telles qu'elles se relisent. */
export type ColonneMemorisee = { cle: string; expression: string };

/** Références figées depuis l'écran et celle qui s'affiche. */
export type ReferencesMemorisees = { choisie: string; references: BaselineVue[] };

/** Sections de rangement : le diagramme, ses colonnes calculées, ses références. */
export const SECTION_DIAGRAMME = "diagramme";
export const SECTION_FORMULES = "formules";
export const SECTION_REFERENCES = "references";

/** Bornes de rangement : au-delà, le stockage du navigateur devient fragile. */
export const MAX_COLONNES_CALCULEES = 20;
export const MAX_REFERENCES = 12;
const MAX_TACHES_REFERENCE = 3000;
const MAX_EXPRESSION = 500;

/* Même règle que le formulaire : refuser ici une colonne acceptée à la saisie
   la ferait disparaître au rechargement sans rien dire. */
const CLE_COLONNE = /^[A-Za-z0-9_-]{1,48}$/;
const JOUR_ISO = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Relit une colonne calculée. Une expression qui ne s'analyse plus — grammaire
 * changée, saisie abîmée — est écartée plutôt qu'affichée en erreur permanente.
 */
function colonneRelue(valeur: unknown): ColonneMemorisee | null {
  if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) return null;
  const brut = valeur as Record<string, unknown>;
  if (typeof brut.cle !== "string" || !CLE_COLONNE.test(brut.cle)) return null;
  if (typeof brut.expression !== "string" || brut.expression.length > MAX_EXPRESSION) return null;
  try {
    compiler(brut.expression);
  } catch {
    return null;
  }
  return { cle: brut.cle, expression: brut.expression };
}

export function chargerColonnesCalculees(
  stockage: Pick<Storage, "getItem">,
  projectId: string,
  operateur: string,
): ColonneMemorisee[] {
  try {
    const brut = stockage.getItem(cleReglages(projectId, operateur, SECTION_FORMULES));
    if (!brut) return [];
    const valeur: unknown = JSON.parse(brut);
    if (!Array.isArray(valeur)) return [];
    const vues = new Set<string>();
    const sortie: ColonneMemorisee[] = [];
    for (const candidat of valeur) {
      const colonne = colonneRelue(candidat);
      if (!colonne || vues.has(colonne.cle)) continue;
      vues.add(colonne.cle);
      sortie.push(colonne);
      if (sortie.length === MAX_COLONNES_CALCULEES) break;
    }
    return sortie;
  } catch {
    return [];
  }
}

export function enregistrerColonnesCalculees(
  stockage: Pick<Storage, "setItem">,
  projectId: string,
  operateur: string,
  colonnes: ColonneMemorisee[],
): void {
  try {
    stockage.setItem(
      cleReglages(projectId, operateur, SECTION_FORMULES),
      JSON.stringify(colonnes.slice(0, MAX_COLONNES_CALCULEES)),
    );
  } catch {
    /* stockage plein ou refusé : l'écran reste utilisable sans mémoire */
  }
}

function tacheReferenceRelue(valeur: unknown): TacheBaseline | null {
  if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) return null;
  const brut = valeur as Record<string, unknown>;
  if (typeof brut.cle !== "string" || !brut.cle) return null;
  const debut =
    brut.debut === null ? null : typeof brut.debut === "string" && JOUR_ISO.test(brut.debut) ? brut.debut : undefined;
  const duree =
    brut.duree === null
      ? null
      : typeof brut.duree === "number" && Number.isFinite(brut.duree) && brut.duree >= 0
        ? brut.duree
        : undefined;
  if (debut === undefined || duree === undefined) return null;
  const tache: TacheBaseline = { cle: brut.cle, debut, duree };
  if (typeof brut.nom === "string" && brut.nom) tache.nom = brut.nom;
  return tache;
}

function referenceRelue(valeur: unknown): BaselineVue | null {
  if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) return null;
  const brut = valeur as Record<string, unknown>;
  if (typeof brut.cle !== "string" || !brut.cle) return null;
  if (typeof brut.nom !== "string" || !brut.nom) return null;
  const date =
    brut.date === null ? null : typeof brut.date === "string" && JOUR_ISO.test(brut.date) ? brut.date : undefined;
  if (date === undefined || !Array.isArray(brut.taches)) return null;
  const taches: TacheBaseline[] = [];
  for (const candidat of brut.taches.slice(0, MAX_TACHES_REFERENCE)) {
    const tache = tacheReferenceRelue(candidat);
    if (tache) taches.push(tache);
  }
  if (taches.length !== Math.min(brut.taches.length, MAX_TACHES_REFERENCE)) return null;
  return { cle: brut.cle, nom: brut.nom, date, taches };
}

/**
 * Relit les références figées depuis l'écran. La référence affichée est rendue
 * seulement si elle existe encore ; sinon la plus récente prend sa place.
 */
export function chargerReferences(
  stockage: Pick<Storage, "getItem">,
  projectId: string,
  operateur: string,
): ReferencesMemorisees {
  const vide: ReferencesMemorisees = { choisie: "", references: [] };
  try {
    const brut = stockage.getItem(cleReglages(projectId, operateur, SECTION_REFERENCES));
    if (!brut) return vide;
    const valeur: unknown = JSON.parse(brut);
    if (!valeur || typeof valeur !== "object" || Array.isArray(valeur)) return vide;
    const objet = valeur as Record<string, unknown>;
    const references: BaselineVue[] = [];
    const cles = new Set<string>();
    for (const candidat of Array.isArray(objet.references) ? objet.references : []) {
      const reference = referenceRelue(candidat);
      if (!reference || cles.has(reference.cle)) continue;
      cles.add(reference.cle);
      references.push(reference);
      if (references.length === MAX_REFERENCES) break;
    }
    const demandee = typeof objet.choisie === "string" ? objet.choisie : "";
    const choisie = references.some((reference) => reference.cle === demandee)
      ? demandee
      : (references[0]?.cle ?? "");
    return { choisie, references };
  } catch {
    return vide;
  }
}

export function enregistrerReferences(
  stockage: Pick<Storage, "setItem">,
  projectId: string,
  operateur: string,
  valeur: ReferencesMemorisees,
): void {
  try {
    stockage.setItem(
      cleReglages(projectId, operateur, SECTION_REFERENCES),
      JSON.stringify({ choisie: valeur.choisie, references: valeur.references.slice(0, MAX_REFERENCES) }),
    );
  } catch {
    /* stockage plein ou refusé : l'écran reste utilisable sans mémoire */
  }
}
