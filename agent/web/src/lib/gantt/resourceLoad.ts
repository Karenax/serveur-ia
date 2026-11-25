/**
 * Charge d'une ressource sur une période (GAN-F03).
 *
 * Le calcul reprend la règle du moteur (`gantt/resource_load.py`) : une
 * affectation apporte `charge / 100` par jour ouvré de sa tâche, la capacité
 * vaut un jour-personne quand le calendrier travaille et que la personne n'est
 * pas absente, le dépassement est la part de charge au-delà de la capacité.
 * Rien n'est inventé : les jours hors calendrier ont une capacité nulle et ne
 * produisent donc jamais de dépassement.
 */
import type { Absence, Affectation, Calendrier, Ressource, TacheProjetee } from "./types";

export type Granularite = "jour" | "semaine";
export type Regroupement = "ressource" | "role";

export type PeriodeCharge = {
  cle: string;
  debut: string;
  fin: string;
  charge: number;
  capacite: number;
  depassement: number;
  taches: string[];
};

export type GroupeCharge = {
  cle: string;
  nom: string;
  role: string | null;
  periodes: PeriodeCharge[];
  charge: number;
  capacite: number;
  depassement: number;
};

const arrondi = (valeur: number) => Math.round(valeur * 100) / 100;

const CLE_SEMAINE = [
  "lundi",
  "mardi",
  "mercredi",
  "jeudi",
  "vendredi",
  "samedi",
  "dimanche",
] as const;

export const depuisIso = (valeur: string) => {
  const [annee, mois, jour] = valeur.split("-").map(Number);
  return new Date(Date.UTC(annee, mois - 1, jour));
};

const versIso = (valeur: Date) => valeur.toISOString().slice(0, 10);

export const estOuvre = (jour: string, calendrier: Calendrier) => {
  const date = depuisIso(jour);
  const rang = (date.getUTCDay() + 6) % 7;
  if (!calendrier.semaine[CLE_SEMAINE[rang]]) return false;
  return !calendrier.feries.includes(jour);
};

const absenceLeJour = (absences: Absence[], ressource: string, jour: string) =>
  absences.some(
    (absence) => absence.ressource === ressource && absence.debut <= jour && jour <= absence.fin,
  );

const lundiDe = (jour: string) => {
  const date = depuisIso(jour);
  const rang = (date.getUTCDay() + 6) % 7;
  date.setUTCDate(date.getUTCDate() - rang);
  return versIso(date);
};

/** Clé de semaine ISO, du type `2027-S07`. */
export const semaineIso = (jour: string) => {
  const date = depuisIso(jour);
  const jeudi = new Date(date.getTime());
  jeudi.setUTCDate(jeudi.getUTCDate() + ((3 - ((date.getUTCDay() + 6) % 7)) % 7) - 3);
  const premiere = new Date(Date.UTC(jeudi.getUTCFullYear(), 0, 4));
  const numero = 1 + Math.round((jeudi.getTime() - premiere.getTime()) / (7 * 86400000));
  return `${jeudi.getUTCFullYear()}-S${String(numero).padStart(2, "0")}`;
};

/** Jours ouvrés d'une tâche projetée, bornes incluses. */
export const joursDeLaTache = (tache: TacheProjetee, calendrier: Calendrier): string[] => {
  if (!tache.debut || !tache.fin_affichee || tache.jalon || tache.duree <= 0) return [];
  const sortie: string[] = [];
  const fin = depuisIso(tache.fin_affichee);
  const curseur = depuisIso(tache.debut);
  while (curseur <= fin) {
    const jour = versIso(curseur);
    if (estOuvre(jour, calendrier)) sortie.push(jour);
    curseur.setUTCDate(curseur.getUTCDate() + 1);
    if (sortie.length > 3660) break;
  }
  return sortie;
};

type Entree = {
  taches: TacheProjetee[];
  affectations: Affectation[];
  ressources: Ressource[];
  absences: Absence[];
  calendrier: Calendrier;
  granularite?: Granularite;
  regroupement?: Regroupement;
};

/**
 * Charge par groupe et par période. Un groupe sans affectation n'apparaît pas ;
 * une période sans charge n'est pas rendue.
 */
export function calculerCharge({
  taches,
  affectations,
  ressources,
  absences,
  calendrier,
  granularite = "semaine",
  regroupement = "ressource",
}: Entree): GroupeCharge[] {
  const projetees = new Map(taches.map((tache) => [tache.cle, tache]));
  const parRessource = new Map(ressources.map((valeur) => [valeur.cle, valeur]));

  const charge = new Map<string, number>();
  const contributeurs = new Map<string, Set<string>>();
  const groupes = new Map<string, { nom: string; role: string | null }>();

  for (const affectation of affectations) {
    const ressource = parRessource.get(affectation.ressource);
    const tache = projetees.get(affectation.tache);
    if (!ressource || !tache || affectation.charge <= 0) continue;
    const libelle = affectation.role || ressource.role || null;
    const cle = regroupement === "ressource" ? ressource.cle : (libelle ?? "sans-role");
    if (!groupes.has(cle)) {
      groupes.set(cle, {
        nom: regroupement === "ressource" ? ressource.nom : (libelle ?? "Sans rôle"),
        role: regroupement === "ressource" ? ressource.role : null,
      });
    }
    for (const jour of joursDeLaTache(tache, calendrier)) {
      const indice = `${cle}|${jour}`;
      charge.set(indice, (charge.get(indice) ?? 0) + affectation.charge / 100);
      const ensemble = contributeurs.get(indice) ?? new Set<string>();
      ensemble.add(tache.cle);
      contributeurs.set(indice, ensemble);
    }
  }

  const resultat: GroupeCharge[] = [];
  for (const [cle, groupe] of [...groupes.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
    const periodes = new Map<string, PeriodeCharge>();
    const indices = [...charge.keys()].filter((indice) => indice.startsWith(`${cle}|`));
    for (const indice of indices) {
      const jour = indice.slice(cle.length + 1);
      const clePeriode = granularite === "jour" ? jour : semaineIso(jour);
      const capacite =
        regroupement === "ressource" && absenceLeJour(absences, cle, jour)
          ? 0
          : estOuvre(jour, calendrier)
            ? 1
            : 0;
      const quantite = charge.get(indice) ?? 0;
      const duJour = [...(contributeurs.get(indice) ?? [])];
      const existante = periodes.get(clePeriode);
      if (existante) {
        existante.charge = arrondi(existante.charge + quantite);
        existante.capacite = arrondi(existante.capacite + capacite);
        existante.depassement = arrondi(existante.depassement + Math.max(0, quantite - capacite));
        for (const contributeur of duJour) {
          if (!existante.taches.includes(contributeur)) existante.taches.push(contributeur);
        }
        if (jour > existante.fin) existante.fin = jour;
      } else {
        periodes.set(clePeriode, {
          cle: clePeriode,
          debut: granularite === "jour" ? jour : lundiDe(jour),
          fin: jour,
          charge: arrondi(quantite),
          capacite: arrondi(capacite),
          depassement: arrondi(Math.max(0, quantite - capacite)),
          taches: duJour,
        });
      }
    }
    const liste = [...periodes.values()]
      .filter((periode) => periode.charge > 0)
      .sort((a, b) => a.debut.localeCompare(b.debut));
    if (liste.length === 0) continue;
    resultat.push({
      cle,
      nom: groupe.nom,
      role: groupe.role,
      periodes: liste,
      charge: arrondi(liste.reduce((somme, periode) => somme + periode.charge, 0)),
      capacite: arrondi(liste.reduce((somme, periode) => somme + periode.capacite, 0)),
      depassement: arrondi(liste.reduce((somme, periode) => somme + periode.depassement, 0)),
    });
  }
  return resultat;
}
