/**
 * Organisation et copie de la structure du planning (GAN-E09).
 *
 * Les commandes de structure ne changent que le brouillon : monter, descendre,
 * indenter et désindenter réordonnent ou déplacent une tâche dans la
 * hiérarchie ; copier et coller produisent des opérations `tache_creer` et
 * `lien`. Une copie rattache ses liens internes au groupe copié et signale les
 * liens qui sortent de la sélection au lieu de les recréer silencieusement.
 */
import type { Lien, Operation, Tache } from "../../lib/gantt/types";

export type Presse = {
  taches: Tache[];
  liens: Lien[];
  externes: Lien[];
  origine: string;
};

const freres = (taches: Tache[], tache: Tache) =>
  taches.filter((valeur) => valeur.parent === tache.parent);

function deplacer(taches: Tache[], cle: string, delta: number): Tache[] {
  const index = taches.findIndex((valeur) => valeur.cle === cle);
  if (index < 0) return taches;
  const tache = taches[index];
  const groupe = freres(taches, tache);
  const rang = groupe.findIndex((valeur) => valeur.cle === cle);
  const cible = groupe[rang + delta];
  if (!cible) return taches;
  const indexCible = taches.findIndex((valeur) => valeur.cle === cible.cle);
  const suivant = taches.slice();
  suivant[index] = cible;
  suivant[indexCible] = tache;
  return suivant;
}

export const monter = (taches: Tache[], cle: string) => deplacer(taches, cle, -1);
export const descendre = (taches: Tache[], cle: string) => deplacer(taches, cle, 1);

export function indenter(taches: Tache[], cle: string): Tache[] {
  const index = taches.findIndex((valeur) => valeur.cle === cle);
  if (index < 0) return taches;
  const tache = taches[index];
  const groupe = freres(taches, tache);
  const rang = groupe.findIndex((valeur) => valeur.cle === cle);
  const precedent = groupe[rang - 1];
  if (!precedent) return taches;
  return taches.map((valeur) => (valeur.cle === cle ? { ...valeur, parent: precedent.cle } : valeur));
}

export function desindenter(taches: Tache[], cle: string): Tache[] {
  const index = taches.findIndex((valeur) => valeur.cle === cle);
  if (index < 0) return taches;
  const tache = taches[index];
  if (!tache.parent) return taches;
  const parent = taches.find((valeur) => valeur.cle === tache.parent);
  return taches.map((valeur) =>
    valeur.cle === cle ? { ...valeur, parent: parent?.parent ?? null } : valeur,
  );
}

export function descendants(taches: Tache[], cle: string): string[] {
  const sortie: string[] = [];
  const visiter = (parent: string) => {
    for (const tache of taches.filter((valeur) => valeur.parent === parent)) {
      sortie.push(tache.cle);
      visiter(tache.cle);
    }
  };
  visiter(cle);
  return sortie;
}

/**
 * Copie une sélection avec ses descendants. Les clés sont préfixées pour ne
 * jamais entrer en collision avec le planning, et les liens internes suivent.
 */
export function copier(taches: Tache[], liens: Lien[], cles: string[], origine: string): Presse {
  const inclues = new Set<string>();
  for (const cle of cles) {
    inclues.add(cle);
    for (const descendant of descendants(taches, cle)) inclues.add(descendant);
  }
  const renommage = new Map<string, string>();
  for (const tache of taches.filter((valeur) => inclues.has(valeur.cle))) {
    renommage.set(tache.cle, `copie-${origine}-${tache.cle}`);
  }
  const copiees = taches
    .filter((valeur) => inclues.has(valeur.cle))
    .map((valeur) => ({
      ...valeur,
      cle: renommage.get(valeur.cle) as string,
      parent: valeur.parent && inclues.has(valeur.parent) ? renommage.get(valeur.parent) ?? null : null,
    }));
  const internes: Lien[] = [];
  const externes: Lien[] = [];
  for (const lien of liens) {
    const dedans = renommage.has(lien.predecesseur) && renommage.has(lien.successeur);
    if (dedans) {
      internes.push({
        ...lien,
        predecesseur: renommage.get(lien.predecesseur) as string,
        successeur: renommage.get(lien.successeur) as string,
      });
    } else if (renommage.has(lien.predecesseur) || renommage.has(lien.successeur)) {
      externes.push(lien);
    }
  }
  return { taches: copiees, liens: internes, externes, origine };
}

/** Opérations de création de la copie, parent cible appliqué à ses racines. */
export function coller(presse: Presse, parent: string | null, nouvelleCle?: () => string): Operation[] {
  const cles = new Map(presse.taches.map(tache => [tache.cle, nouvelleCle?.() ?? tache.cle]));
  const operations: Operation[] = presse.taches.map((tache) => ({
    type: "tache_creer",
    valeurs: {
      cle: cles.get(tache.cle),
      nom: tache.nom,
      type: tache.type,
      duree: tache.duree,
      parent: tache.parent ? cles.get(tache.parent) : parent,
      debut: tache.debut,
      contrainte: tache.contrainte,
      avancement: tache.avancement,
      priorite: tache.priorite,
      responsable: tache.responsable,
    },
  }));
  for (const lien of presse.liens) {
    operations.push({
      type: "lien",
      valeurs: {
        action: "creer",
        predecesseur: cles.get(lien.predecesseur),
        successeur: cles.get(lien.successeur),
        type: lien.type,
        decalage: lien.decalage,
        fermete: lien.fermete,
      },
    });
  }
  return operations;
}

/** Tâches retirées par une suppression : la tâche et tous ses descendants. */
export function aRetirer(taches: Tache[], cles: string[]): string[] {
  const sortie = new Set<string>();
  for (const cle of cles) {
    sortie.add(cle);
    for (const descendant of descendants(taches, cle)) sortie.add(descendant);
  }
  return [...sortie];
}
