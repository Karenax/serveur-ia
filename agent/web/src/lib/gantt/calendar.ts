/**
 * Calendrier de travail et incidence d'une exception (GAN-F09).
 *
 * Le calcul suit le calendrier du contrat : un jour est ouvré quand la semaine
 * type le déclare travaillé et qu'il n'est pas férié. L'incidence d'une exception
 * est une estimation explicite : elle compare le nombre de jours ouvrés du projet
 * avant et après, sans prétendre réordonnancer les tâches.
 */
import type { Calendrier, JourSemaine } from "./types";

export const JOURS: { cle: JourSemaine; libelle: string }[] = [
  { cle: "lundi", libelle: "Lundi" },
  { cle: "mardi", libelle: "Mardi" },
  { cle: "mercredi", libelle: "Mercredi" },
  { cle: "jeudi", libelle: "Jeudi" },
  { cle: "vendredi", libelle: "Vendredi" },
  { cle: "samedi", libelle: "Samedi" },
  { cle: "dimanche", libelle: "Dimanche" },
];

const RANG: JourSemaine[] = [
  "lundi",
  "mardi",
  "mercredi",
  "jeudi",
  "vendredi",
  "samedi",
  "dimanche",
];

export const jourSemaineDe = (iso: string): JourSemaine => {
  const date = new Date(`${iso}T00:00:00Z`);
  return RANG[(date.getUTCDay() + 6) % 7];
};

export const dateValide = (iso: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(iso) &&
  !Number.isNaN(Date.parse(`${iso}T00:00:00Z`)) &&
  new Date(`${iso}T00:00:00Z`).toISOString().slice(0, 10) === iso;

export function estOuvre(iso: string, calendrier: Calendrier): boolean {
  if (calendrier.feries.includes(iso)) return false;
  return !!calendrier.semaine[jourSemaineDe(iso)];
}

/**
 * Dernière date ouvrée d'une tâche commençant à `debut` et durant `duree`
 * jours ouvrés, borne de début incluse. C'est la fin affichée de la barre :
 * la durée reste en jours ouvrés, la barre couvre les jours civils entre le
 * début et cette fin incluse (les jours chômés intermédiaires restent dans
 * l'enveloppe). Un jalon (`duree` 0) rend son début.
 */
export function finOuvree(calendrier: Calendrier, debut: string, duree: number): string {
  if (!dateValide(debut) || duree <= 0) return debut;
  let restantes = duree - (estOuvre(debut, calendrier) ? 1 : 0);
  let curseur = new Date(`${debut}T00:00:00Z`);
  let garde = 0;
  while (restantes > 0 && garde < 3660) {
    curseur.setUTCDate(curseur.getUTCDate() + 1);
    garde += 1;
    const iso = curseur.toISOString().slice(0, 10);
    if (estOuvre(iso, calendrier)) restantes -= 1;
    if (restantes === 0) return iso;
  }
  return curseur.toISOString().slice(0, 10);
}

/** Jours ouvrés d'un intervalle, bornes incluses. */
export function joursOuvres(calendrier: Calendrier, debut: string, fin: string): string[] {
  if (!dateValide(debut) || !dateValide(fin) || fin < debut) return [];
  const sortie: string[] = [];
  const curseur = new Date(`${debut}T00:00:00Z`);
  const borne = new Date(`${fin}T00:00:00Z`);
  let garde = 0;
  while (curseur <= borne && garde < 3660) {
    const iso = curseur.toISOString().slice(0, 10);
    if (estOuvre(iso, calendrier)) sortie.push(iso);
    curseur.setUTCDate(curseur.getUTCDate() + 1);
    garde += 1;
  }
  return sortie;
}

export function basculerJour(calendrier: Calendrier, jour: JourSemaine): Calendrier {
  return {
    ...calendrier,
    semaine: { ...calendrier.semaine, [jour]: !calendrier.semaine[jour] },
  };
}

export function ajouterFerie(calendrier: Calendrier, iso: string): Calendrier | { erreur: string } {
  if (!dateValide(iso)) return { erreur: "Attendu une date au format AAAA-MM-JJ." };
  if (calendrier.feries.includes(iso)) return { erreur: `${iso} est déjà férié.` };
  return { ...calendrier, feries: [...calendrier.feries, iso].sort() };
}

export function retirerFerie(calendrier: Calendrier, iso: string): Calendrier {
  return { ...calendrier, feries: calendrier.feries.filter((valeur) => valeur !== iso) };
}

export type Incidence = {
  joursAvant: number;
  joursApres: number;
  ecart: number;
  finAvant: string | null;
  finApres: string | null;
  phrase: string;
};

/**
 * Incidence d'un calendrier modifié sur une période de projet : nombre de jours
 * ouvrés et fin estimée. C'est une estimation, pas un réordonnancement.
 */
export function incidence(
  avant: Calendrier,
  apres: Calendrier,
  debut: string,
  fin: string,
): Incidence {
  const joursAvant = joursOuvres(avant, debut, fin);
  const joursApres = joursOuvres(apres, debut, fin);
  const ecart = joursApres.length - joursAvant.length;
  const phrase =
    ecart === 0
      ? "Le nombre de jours ouvrés ne change pas sur cette période."
      : ecart > 0
        ? `Le calendrier ajoute ${ecart} jour(s) ouvré(s) sur la période : la fin estimée avance.`
        : `Le calendrier retire ${Math.abs(ecart)} jour(s) ouvré(s) sur la période : la fin estimée recule.`;
  return {
    joursAvant: joursAvant.length,
    joursApres: joursApres.length,
    ecart,
    finAvant: joursAvant.length ? joursAvant[joursAvant.length - 1] : null,
    finApres: joursApres.length ? joursApres[joursApres.length - 1] : null,
    phrase,
  };
}
