/**
 * Échelle de temps de la chronologie (GAN-E05).
 *
 * Tous les calculs se font en jours civils UTC : une date `AAAA-MM-JJ` désigne
 * un jour, jamais un instant. Une semaine civile suit la norme ISO — lundi
 * premier, semaine 1 contenant le 4 janvier — et une semaine relative se compte
 * depuis le début du projet. Les deux numérotations sont affichées : la civile
 * pour situer dans l'année, la relative pour suivre l'avancement du chantier.
 */

export type Zoom = "jour" | "semaine" | "mois" | "annee";

/**
 * Niveau de lecture porté par chaque échelle : l'année situe les phases et les
 * jalons, le mois les lots, la semaine et le jour le détail des tâches. Le
 * libellé est affiché à côté du zoom pour que le changement d'échelle ne soit
 * pas seulement une affaire de largeur de colonne.
 */
export type NiveauLecture = "phases" | "lots" | "detail";

export const NIVEAU_ZOOM: Record<Zoom, NiveauLecture> = {
  annee: "phases",
  mois: "lots",
  semaine: "detail",
  jour: "detail",
};

export const LIBELLE_NIVEAU: Record<NiveauLecture, string> = {
  phases: "Phases et jalons",
  lots: "Lots",
  detail: "Détail des tâches",
};

export const libelleNiveau = (zoom: Zoom): string => LIBELLE_NIVEAU[NIVEAU_ZOOM[zoom]];


export const LARGEUR_JOUR: Record<Zoom, number> = { jour: 28, semaine: 10, mois: 3.5, annee: 1.2 };

const JOUR = 86_400_000;

const temps = (date: string) => Date.parse(`${date}T00:00:00Z`);

export const iso = (millisecondes: number) => new Date(millisecondes).toISOString().slice(0, 10);

/**
 * Jour civil du fuseau local, au format `AAAA-MM-JJ`.
 *
 * `toISOString()` rend le jour UTC : en fin de soirée en France, il annonce
 * déjà demain et fait apparaître du retard qui n'existe pas. Toutes les
 * comparaisons « aujourd'hui » et « en retard » passent par cette fonction.
 */
export function jourCivilLocal(instant: Date = new Date()): string {
  const annee = instant.getFullYear();
  const mois = String(instant.getMonth() + 1).padStart(2, "0");
  const jour = String(instant.getDate()).padStart(2, "0");
  return `${annee}-${mois}-${jour}`;
}

export function estDateValide(date: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
  const millisecondes = temps(date);
  return Number.isFinite(millisecondes) && iso(millisecondes) === date;
}

/** Nombre de jours civils de `a` vers `b`, négatif si `b` précède `a`. */
export function joursEntre(a: string, b: string): number {
  return Math.round((temps(b) - temps(a)) / JOUR);
}

export function ajouterJours(date: string, nombre: number): string {
  return iso(temps(date) + nombre * JOUR);
}

/** Numéro de semaine ISO 8601, de 1 à 53. */
export function numeroSemaine(date: string): number {
  const millisecondes = temps(date);
  const jour = (new Date(millisecondes).getUTCDay() + 6) % 7;
  const jeudi = millisecondes + (3 - jour) * JOUR;
  const annee = new Date(jeudi).getUTCFullYear();
  const premierJanvier = Date.parse(`${annee}-01-01T00:00:00Z`);
  return Math.floor((jeudi - premierJanvier) / JOUR / 7) + 1;
}

/** Lundi de la semaine ISO contenant `date`. */
export function lundiDeLaSemaine(date: string): string {
  const millisecondes = temps(date);
  const jour = (new Date(millisecondes).getUTCDay() + 6) % 7;
  return ajouterJours(date, -jour);
}

export type Jour = { date: string; ouvrable: boolean; aujourdhui: boolean; weekEnd: boolean };
export type Semaine = { numero: number; relative: number; debut: string; jours: number; cle: string };
export type Mois = { cle: string; libelle: string; jours: number; annee: number; mois: number };
export type Annee = { cle: string; annee: number; jours: number };

export type Echelle = {
  debut: string;
  fin: string;
  zoom: Zoom;
  largeurJour: number;
  totalJours: number;
  jours: Jour[];
  semaines: Semaine[];
  mois: Mois[];
  annees: Annee[];
};

const MOIS_FR = [
  "janvier",
  "février",
  "mars",
  "avril",
  "mai",
  "juin",
  "juillet",
  "août",
  "septembre",
  "octobre",
  "novembre",
  "décembre",
];

/**
 * Construit l'échelle entre deux dates incluses, avec une marge d'une semaine de
 * chaque côté pour que les barres des extrémités ne touchent pas le bord.
 */
export function construireEchelle({
  debut,
  fin,
  zoom,
  aujourdhui,
  joursChomes = new Set<string>(),
  largeurDisponible = 0,
}: {
  debut: string;
  fin: string;
  zoom: Zoom;
  aujourdhui?: string;
  joursChomes?: Set<string>;
  largeurDisponible?: number;
}): Echelle {
  const premier = lundiDeLaSemaine(ajouterJours(debut, -7));
  const dernier = ajouterJours(fin, 7);
  const total = Math.max(1, joursEntre(premier, dernier) + 1);
  const jours: Jour[] = [];
  for (let index = 0; index < total; index += 1) {
    const date = ajouterJours(premier, index);
    const jourSemaine = new Date(temps(date)).getUTCDay();
    jours.push({
      date,
      ouvrable: jourSemaine !== 0 && jourSemaine !== 6 && !joursChomes.has(date),
      aujourdhui: date === aujourdhui,
      weekEnd: jourSemaine === 0 || jourSemaine === 6,
    });
  }

  const semaines: Semaine[] = [];
  const mois: Mois[] = [];
  const annees: Annee[] = [];
  const origine = lundiDeLaSemaine(debut);
  for (const jour of jours) {
    const lundi = lundiDeLaSemaine(jour.date);
    const derniere = semaines[semaines.length - 1];
    if (!derniere || derniere.debut !== lundi) {
      semaines.push({
        numero: numeroSemaine(jour.date),
        relative: joursEntre(origine, lundi) / 7 + 1,
        debut: lundi,
        jours: 1,
        cle: lundi,
      });
    } else {
      derniere.jours += 1;
    }
    const annee = Number(jour.date.slice(0, 4));
    const moisNombre = Number(jour.date.slice(5, 7));
    const cleMois = `${annee}-${String(moisNombre).padStart(2, "0")}`;
    const dernierMois = mois[mois.length - 1];
    if (!dernierMois || dernierMois.cle !== cleMois) {
      mois.push({
        cle: cleMois,
        libelle: `${MOIS_FR[moisNombre - 1]} ${annee}`,
        jours: 1,
        annee,
        mois: moisNombre,
      });
    } else {
      dernierMois.jours += 1;
    }
    const derniereAnnee = annees[annees.length - 1];
    if (!derniereAnnee || derniereAnnee.annee !== annee) {
      annees.push({ cle: String(annee), annee, jours: 1 });
    } else {
      derniereAnnee.jours += 1;
    }
  }

  return {
    debut: premier,
    fin: dernier,
    zoom,
    largeurJour: Math.max(LARGEUR_JOUR[zoom], largeurDisponible / total),
    totalJours: total,
    jours,
    semaines,
    mois,
    annees,
  };
}

/** Position en pixels d'une date, en jours civils depuis le début de l'échelle. */
export function positionDate(echelle: Echelle, date: string): number {
  return joursEntre(echelle.debut, date) * echelle.largeurJour;
}

/** Largeur en pixels d'une tâche dont les jours de début et de fin sont inclus. */
export function largeurTache(echelle: Echelle, debut: string, fin: string): number {
  return Math.max(echelle.largeurJour, (joursEntre(debut, fin) + 1) * echelle.largeurJour);
}

/** Dates de début et de fin utiles à l'échelle d'un ensemble de tâches. */
export function bornesDesTaches(
  taches: { debut: string | null; fin: string | null }[],
): { debut: string; fin: string } | null {
  const debuts = taches.map((tache) => tache.debut).filter((valeur): valeur is string => !!valeur);
  const fins = taches.map((tache) => tache.fin).filter((valeur): valeur is string => !!valeur);
  if (!debuts.length || !fins.length) return null;
  const debut = debuts.slice().sort()[0];
  const fin = fins.slice().sort()[fins.length - 1];
  return { debut, fin };
}

/**
 * Période d'axe proposée quand aucune ligne n'est datée : six semaines à
 * partir de la semaine courante (lundi inclus). L'axe couvre ainsi un projet
 * sans date sans attribuer de date au projet ni aux jalons.
 */
export function periodeParDefaut(aujourdhui: string): { debut: string; fin: string } {
  const debut = lundiDeLaSemaine(aujourdhui);
  return { debut, fin: ajouterJours(debut, 6 * 7 - 1) };
}
