/**
 * Client du planning hors ligne (GAN-G13).
 *
 * L'éditeur React tourne sur l'origine du relais local, à côté des routes
 * `/client/gantt/local/*`. Les appels sont donc directs, sans préfixe de
 * portail ni jeton : le relais applique déjà sa porte d'authentification.
 * Les lectures et les calculs reprennent le contrat de `types.ts` ; les gestes
 * de fichier gardent les noms et les clés de `client-qwen/gantt_routes.py`.
 */
import { ConflitRevision, ErreurGantt, type OptionsRequete } from "./api";
import type {
  CorpsApplication,
  CorpsSimulation,
  Drapeaux,
  EtatProjet,
  Operation,
  ReponseApplication,
  ReponseSimulation,
} from "./types";

const PREFIXE = "/client/gantt/local/";
const MAX_GAN = 8 * 1024 * 1024;
const INJOIGNABLE = "Le planning local est injoignable.";

export type ReponseAnnulation = {
  id: string;
  revision: number;
  operations: Operation[];
};

export type PlanningListe = {
  nom: string;
  modifie: number;
};

export type TacheRecapitulatif = {
  cle: string | null;
  nom: string | null;
  type: string;
  debut: string | null;
  duree: number | null;
  fin: string | null;
};

/** Réponse des gestes de session : mêmes clés que `SessionLocale.recapitulatif()`. */
export type RecapitulatifPlanning = {
  ouvert: boolean;
  fichier: string;
  version: number;
  empreinte: string;
  taches: number;
  liens: number;
  ordonnance: boolean;
  version_moteur: string | null;
  diagnostics: number;
  rapport_gan: string[];
  modifie_dehors: boolean;
  liste: TacheRecapitulatif[];
  liste_tronquee: boolean;
};

export type ExportPlanningLocal = {
  nom: string;
  blob: Blob;
  rapport: string[];
};

type Demande = {
  methode?: "GET" | "POST";
  corps?: unknown;
  parametres?: Record<string, string>;
  signal?: AbortSignal;
};

const messageDe = (erreur: unknown, defaut: string) =>
  erreur instanceof Error && erreur.message ? erreur.message : defaut;

async function messageRelais(reponse: Response): Promise<string> {
  try {
    const corps = (await reponse.json()) as {
      error?: { message?: unknown };
      detail?: unknown;
    };
    if (typeof corps?.error?.message === "string" && corps.error.message) {
      return corps.error.message;
    }
    if (typeof corps?.detail === "string" && corps.detail) return corps.detail;
  } catch {
    /* corps vide ou non JSON : le message par défaut suffit */
  }
  return `La demande locale a été refusée (statut ${reponse.status}).`;
}

async function appel<T>(action: string, demande: Demande = {}): Promise<T> {
  const requete = demande.parametres
    ? `?${new URLSearchParams(demande.parametres).toString()}`
    : "";
  const entetes = new Headers();
  let corps: BodyInit | undefined;
  if (demande.corps !== undefined) {
    entetes.set("Content-Type", "application/json");
    corps = JSON.stringify(demande.corps);
  }

  let reponse: Response;
  try {
    reponse = await fetch(`${PREFIXE}${action}${requete}`, {
      method: demande.methode ?? (demande.corps === undefined ? "GET" : "POST"),
      headers: entetes,
      body: corps,
      signal: demande.signal,
    });
  } catch (erreur) {
    if (erreur instanceof Error && erreur.name === "AbortError") throw erreur;
    throw new ErreurGantt(0, INJOIGNABLE);
  }

  if (!reponse.ok) {
    const message = await messageRelais(reponse);
    if (reponse.status === 409) throw new ConflitRevision(message);
    throw new ErreurGantt(reponse.status, message);
  }

  try {
    return (await reponse.json()) as T;
  } catch (erreur) {
    if (erreur instanceof Error && erreur.name === "AbortError") throw erreur;
    throw new ErreurGantt(reponse.status, "Le relais a renvoyé une réponse illisible.");
  }
}

/** Le document est local : toutes les capacités d'édition sont ouvertes. */
const DRAPEAUX_LOCAUX: Drapeaux = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};

export async function lireEtat(nom: string, options: OptionsRequete = {}): Promise<EtatProjet> {
  return appel<EtatProjet>("atelier", {
    parametres: { nom },
    signal: options.signal,
  });
}

export async function lireDrapeaux(
  _nom: string,
  _options: OptionsRequete = {},
): Promise<Drapeaux> {
  return { ...DRAPEAUX_LOCAUX };
}

export async function simuler(
  nom: string,
  corps: CorpsSimulation,
  options: OptionsRequete = {},
): Promise<ReponseSimulation> {
  return appel<ReponseSimulation>("atelier-simuler", {
    methode: "POST",
    corps: { nom, operations: corps.operations, expected_revision: corps.expected_revision },
    signal: options.signal,
  });
}

export async function appliquer(
  nom: string,
  corps: CorpsApplication,
  options: OptionsRequete = {},
): Promise<ReponseApplication> {
  const { instantane: _instantane, ...demande } = corps;
  return appel<ReponseApplication>("atelier-appliquer", {
    methode: "POST",
    corps: { ...demande, nom },
    signal: options.signal,
  });
}

export async function lireAnnulation(
  nom: string,
  options: OptionsRequete = {},
): Promise<ReponseAnnulation> {
  return appel<ReponseAnnulation>("atelier-annuler", {
    methode: "POST",
    corps: { nom },
    signal: options.signal,
  });
}

/** Même surface que `api.ts`, branchée sur le document local ouvert. */
export const planningLocal = {
  lireEtat,
  lireDrapeaux,
  simuler,
  appliquer,
  lireAnnulation,
};

export async function listerPlannings(
  options: OptionsRequete = {},
): Promise<{ plannings: PlanningListe[] }> {
  return appel<{ plannings: PlanningListe[] }>("liste", { signal: options.signal });
}

export async function ouvrirPlanning(
  nom: string,
  options: OptionsRequete = {},
): Promise<RecapitulatifPlanning> {
  return appel<RecapitulatifPlanning>("ouvrir", {
    methode: "POST",
    corps: { nom },
    signal: options.signal,
  });
}

export async function creerPlanning(
  nom: string,
  options: OptionsRequete = {},
): Promise<RecapitulatifPlanning> {
  return appel<RecapitulatifPlanning>("creer", {
    methode: "POST",
    corps: { nom },
    signal: options.signal,
  });
}

function base64DepuisOctets(octets: Uint8Array): string {
  const morceaux: string[] = [];
  const taille = 0x8000;
  for (let debut = 0; debut < octets.length; debut += taille) {
    morceaux.push(String.fromCharCode(...octets.subarray(debut, debut + taille)));
  }
  return btoa(morceaux.join(""));
}

function octetsDepuisBase64(valeur: string): Uint8Array {
  const binaire = atob(valeur);
  const octets = new Uint8Array(binaire.length);
  for (let index = 0; index < binaire.length; index += 1) {
    octets[index] = binaire.charCodeAt(index);
  }
  return octets;
}

export async function importerPlanning(
  fichier: File,
  nom: string = fichier.name,
  options: OptionsRequete = {},
): Promise<RecapitulatifPlanning> {
  if (fichier.size > MAX_GAN) {
    throw new ErreurGantt(413, "Le fichier .gan doit faire au plus 8 Mio.");
  }
  const contenu = base64DepuisOctets(new Uint8Array(await fichier.arrayBuffer()));
  return appel<RecapitulatifPlanning>("ouvrir-copie-gan", {
    methode: "POST",
    corps: { nom, contenu },
    signal: options.signal,
  });
}

export async function enregistrerPlanning(
  nom: string,
  options: OptionsRequete = {},
): Promise<RecapitulatifPlanning> {
  return appel<RecapitulatifPlanning>("enregistrer", {
    methode: "POST",
    corps: { nom },
    signal: options.signal,
  });
}

export async function enregistrerPlanningSous(
  nom: string,
  nouveau: string,
  options: OptionsRequete = {},
): Promise<RecapitulatifPlanning> {
  return appel<RecapitulatifPlanning>("enregistrer-sous", {
    methode: "POST",
    corps: { nom, nouveau },
    signal: options.signal,
  });
}

export async function exporterPlanning(
  nom: string,
  options: OptionsRequete = {},
): Promise<ExportPlanningLocal> {
  const recu = await appel<{ fichier: string; contenu: string; rapport: string[] }>(
    "exporter-gan",
    {
      methode: "POST",
      corps: { nom },
      signal: options.signal,
    },
  );
  let data: Blob;
  try {
    const octets = octetsDepuisBase64(recu.contenu);
    data = new Blob([octets.buffer as ArrayBuffer], {
      type: "application/x-ganttproject",
    });
  } catch (erreur) {
    throw new ErreurGantt(0, messageDe(erreur, "Le planning exporté est illisible."));
  }
  return { nom: recu.fichier, blob: data, rapport: recu.rapport ?? [] };
}
